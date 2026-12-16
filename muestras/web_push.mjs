// Notificaciones push al celular (Web Push) SIN librerías: solo el módulo «crypto» que ya trae Node.
//
// Para mandar un aviso a un teléfono hacen falta dos cosas:
//   1. CIFRAR el mensaje para ese teléfono (RFC 8291, «aes128gcm»): ECDH P-256 + HKDF + AES-128-GCM.
//      Solo el teléfono destinatario lo puede leer; ni el servicio de push (Google, Apple, Mozilla) lo ve.
//   2. FIRMAR el pedido con VAPID (RFC 8292): un JWT ES256 que prueba que el aviso lo manda el dueño de las llaves.
//
// En el sistema real, un trigger de Postgres (pg_net) llama a una función de servidor cuando se crea o cambia
// un pedido, y esa función manda el aviso a los usuarios de ciertos roles.
//
// Prueba local:  node web_push.mjs   (cifra un mensaje y lo descifra como lo haría el teléfono)
import crypto from "node:crypto";

const b64u = (b) => Buffer.from(b).toString("base64url");
const deB64u = (s) => Buffer.from(String(s || ""), "base64url");
const hkdf = (sal, ikm, info, largo) => Buffer.from(crypto.hkdfSync("sha256", ikm, sal, Buffer.from(info), largo));

/** Cifra `texto` para la suscripción (p256dh, auth) del teléfono. Devuelve el cuerpo listo para enviar. */
export function cifrar(texto, p256dh, auth) {
  const ua = deB64u(p256dh), secreto = deB64u(auth);
  if (ua.length !== 65 || secreto.length !== 16) throw new Error("Suscripción inválida.");
  const ecdh = crypto.createECDH("prime256v1");
  ecdh.generateKeys();
  const asPub = ecdh.getPublicKey();
  const compartido = ecdh.computeSecret(ua);
  const ikm = hkdf(secreto, compartido, Buffer.concat([Buffer.from("WebPush: info\0"), ua, asPub]), 32);
  const sal = crypto.randomBytes(16);
  const cek = hkdf(sal, ikm, "Content-Encoding: aes128gcm\0", 16);
  const nonce = hkdf(sal, ikm, "Content-Encoding: nonce\0", 12);
  const c = crypto.createCipheriv("aes-128-gcm", cek, nonce);
  const cifrado = Buffer.concat([c.update(Buffer.concat([Buffer.from(texto), Buffer.from([2])])), c.final(), c.getAuthTag()]);
  const rs = Buffer.alloc(4); rs.writeUInt32BE(4096);
  return Buffer.concat([sal, rs, Buffer.from([asPub.length]), asPub, cifrado]);
}

/** Encabezado Authorization con la firma VAPID (JWT ES256) para ese endpoint. */
export function firmaVapid(endpoint, publicaB64u, privadaB64u, contacto) {
  const pub = deB64u(publicaB64u), d = deB64u(privadaB64u);
  const llave = crypto.createPrivateKey({ format: "jwk", key: {
    kty: "EC", crv: "P-256", d: b64u(Buffer.concat([Buffer.alloc(Math.max(0, 32 - d.length)), d])),
    x: b64u(pub.subarray(1, 33)), y: b64u(pub.subarray(33, 65)) } });
  const cab = b64u(JSON.stringify({ typ: "JWT", alg: "ES256" }));
  const datos = b64u(JSON.stringify({ aud: new URL(endpoint).origin, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: contacto }));
  const firma = crypto.sign("sha256", Buffer.from(`${cab}.${datos}`), { key: llave, dsaEncoding: "ieee-p1363" });
  return `vapid t=${cab}.${datos}.${b64u(firma)}, k=${publicaB64u}`;
}

/** Manda `mensaje` ({title, body, url, tag}) a una suscripción. Devuelve el código HTTP del servicio de push.
 *  404/410 = el teléfono ya no existe o quitó el permiso: hay que borrar esa suscripción. */
export async function enviar(sub, mensaje, llaves) {
  const r = await fetch(sub.endpoint, {
    method: "POST",
    body: cifrar(JSON.stringify(mensaje), sub.keys.p256dh, sub.keys.auth),
    headers: {
      Authorization: firmaVapid(sub.endpoint, llaves.publica, llaves.privada, llaves.contacto),
      TTL: "86400", Urgency: "high", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
    },
  });
  return r.status;
}

/** Genera un par de llaves VAPID (se hace una sola vez y se guardan como variables de entorno). */
export function nuevasLlavesVapid() {
  const e = crypto.createECDH("prime256v1");
  e.generateKeys();
  return { publica: b64u(e.getPublicKey()), privada: b64u(e.getPrivateKey()) };
}

// ------------------------------------------------------------------------------------------------
// Prueba: hace de «teléfono», cifra un mensaje para él y lo descifra como lo haría el navegador.
// ------------------------------------------------------------------------------------------------
function descifrarComoTelefono(cuerpo, telefono, auth) {
  const sal = cuerpo.subarray(0, 16), largoLlave = cuerpo[20];
  const asPub = cuerpo.subarray(21, 21 + largoLlave), datos = cuerpo.subarray(21 + largoLlave);
  const compartido = telefono.computeSecret(asPub);
  const ikm = hkdf(auth, compartido, Buffer.concat([Buffer.from("WebPush: info\0"), telefono.getPublicKey(), asPub]), 32);
  const cek = hkdf(sal, ikm, "Content-Encoding: aes128gcm\0", 16);
  const nonce = hkdf(sal, ikm, "Content-Encoding: nonce\0", 12);
  const d = crypto.createDecipheriv("aes-128-gcm", cek, nonce);
  d.setAuthTag(datos.subarray(datos.length - 16));
  const plano = Buffer.concat([d.update(datos.subarray(0, datos.length - 16)), d.final()]);
  return plano.subarray(0, plano.lastIndexOf(2)).toString();
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const telefono = crypto.createECDH("prime256v1"); telefono.generateKeys();
  const auth = crypto.randomBytes(16);
  const mensaje = JSON.stringify({ title: "Pedido 1234 por firmar", body: "Toca para firmar", url: "/#/pedido/1234" });
  const cuerpo = cifrar(mensaje, b64u(telefono.getPublicKey()), b64u(auth));
  console.log(`Cifrado: ${cuerpo.length} bytes`);
  console.log("El teléfono lee:", descifrarComoTelefono(cuerpo, telefono, auth));
  const llaves = nuevasLlavesVapid();
  console.log("Firma VAPID:", firmaVapid("https://push.ejemplo.com/abc", llaves.publica, llaves.privada, "mailto:dev@ejemplo.com").slice(0, 60) + "…");
}
