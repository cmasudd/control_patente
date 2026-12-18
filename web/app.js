// SPDX-License-Identifier: GPL-3.0-only
// Panel web de los totales diarios por cámara. Los permisos reales los aplican las reglas de
// Realtime Database (database.rules.json); esta página solo muestra u oculta según el rol.
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js";
import {
  getAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut,
  createUserWithEmailAndPassword, sendPasswordResetEmail,
} from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { getDatabase, ref, onValue, get, set, update, off } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-database.js";

// Configuración web del proyecto (pública por diseño: la seguridad está en las reglas).
const config = {
  apiKey: "AIzaSyAJtjQunXCGVHTXq1t7L6fj_1GbfydqLP4",
  authDomain: "vehiculo-ai.firebaseapp.com",
  databaseURL: "https://vehiculo-ai-default-rtdb.firebaseio.com",
  projectId: "vehiculo-ai",
  appId: "1:648494218858:web:b13fb025c75e65416bd413",
};
const SUPERADMIN = "vpe22RTEHpOX5qw6h4CTCSfpByE3"; // igual que en database.rules.json
const TIPOS = [["auto", "Autos"], ["moto", "Motos"], ["bus", "Buses"], ["camion", "Camiones"]];

const app = initializeApp(config);
const auth = getAuth(app);
const db = getDatabase(app);
// Segunda instancia solo para crear cuentas sin cerrar la sesión del administrador.
const authCreador = getAuth(initializeApp(config, "creador"));

const $ = (id) => document.getElementById(id);
const vistas = ["v-login", "v-sin-acceso", "v-datos", "v-admin"];
let conteos = {}, perfil = null, refConteos = null, refUsuarios = null;

function mostrar(vista) {
  for (const v of vistas) $(v).hidden = v !== vista;
}
function hoy() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function mensaje(id, texto, ok = false) {
  $(id).textContent = texto;
  $(id).classList.toggle("ok", ok);
}
function error(e) {
  const c = e?.code || "";
  if (c.includes("invalid-credential") || c.includes("wrong-password") || c.includes("user-not-found"))
    return "Correo o contraseña incorrectos.";
  if (c.includes("email-already-in-use")) return "Ese correo ya tiene cuenta.";
  if (c.includes("weak-password")) return "La contraseña debe tener al menos 8 caracteres.";
  if (c.includes("too-many-requests")) return "Demasiados intentos. Espera unos minutos.";
  if (c.includes("PERMISSION_DENIED") || String(e).includes("permission")) return "Sin permiso.";
  return "Error: " + (e?.message || e);
}

// ---------------------------------------------------------------- sesión
$("f-login").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  mensaje("l-msg", "");
  try {
    await signInWithEmailAndPassword(auth, $("l-email").value.trim(), $("l-clave").value);
  } catch (e) {
    mensaje("l-msg", error(e));
  }
});
$("olvide").addEventListener("click", async () => {
  const email = $("l-email").value.trim();
  if (!email) return mensaje("l-msg", "Escribe tu correo arriba y vuelve a presionar.");
  try {
    await sendPasswordResetEmail(auth, email);
    mensaje("l-msg", "Si el correo tiene cuenta, te llegará un enlace para cambiar la contraseña.", true);
  } catch (e) {
    mensaje("l-msg", error(e));
  }
});
$("salir").addEventListener("click", () => signOut(auth));
$("ir-admin").addEventListener("click", () => { mostrar("v-admin"); escucharUsuarios(); });
$("volver").addEventListener("click", () => mostrar("v-datos"));

onAuthStateChanged(auth, async (u) => {
  if (refConteos) off(refConteos);
  if (refUsuarios) off(refUsuarios);
  refConteos = refUsuarios = null;
  perfil = null;
  if (!u) {
    $("sesion").hidden = true;
    return mostrar("v-login");
  }
  $("sesion").hidden = false;
  $("quien").textContent = u.email;
  let datos = null;
  try {
    datos = (await get(ref(db, `usuarios/${u.uid}`))).val();
  } catch { /* sin registro o sin permiso */ }
  if (u.uid === SUPERADMIN && (!datos || datos.rol !== "admin" || !datos.activo)) {
    datos = { email: u.email, rol: "admin", activo: true, creado: new Date().toISOString() };
    await set(ref(db, `usuarios/${u.uid}`), datos);
  }
  perfil = datos || { activo: false };
  const admin = u.uid === SUPERADMIN || (perfil.rol === "admin" && perfil.activo);
  $("ir-admin").hidden = !admin;
  $("gestion").hidden = !admin;
  if (!(u.uid === SUPERADMIN || perfil.activo)) return mostrar("v-sin-acceso");
  mostrar("v-datos");
  escucharConteos();
});

// ---------------------------------------------------------------- datos
$("dia").value = hoy();
$("dia").addEventListener("change", dibujar);
$("camara").addEventListener("change", dibujar);

function escucharConteos() {
  refConteos = ref(db, "conteos");
  onValue(refConteos, (s) => {
    conteos = s.val() || {};
    const sel = $("camara"), actual = sel.value;
    sel.replaceChildren(...Object.keys(conteos).sort().map((c) => new Option(c, c)));
    if (actual && conteos[actual]) sel.value = actual;
    const g = $("g-camara"), gActual = g.value;
    g.replaceChildren(new Option("Todas las cámaras", "*"), ...Object.keys(conteos).sort().map((c) => new Option(c, c)));
    g.value = gActual || $("camara").value || "*";
    dibujar();
  }, (e) => { $("actualizado").textContent = error(e); });
}

const par = (x) => `${x?.entra ?? 0} / ${x?.sale ?? 0}`;

function dibujar() {
  const dias = conteos[$("camara").value] || {};
  const d = dias[$("dia").value];
  $("t-entra").textContent = d ? d.total.entra : "—";
  $("t-sale").textContent = d ? d.total.sale : "—";
  $("actualizado").textContent = d?.actualizado
    ? "Actualizado " + new Date(d.actualizado).toLocaleString("es-CL")
    : (Object.keys(conteos).length ? "Sin datos ese día" : "Aún no hay datos");
  $("tipos").replaceChildren(...TIPOS.map(([k, nombre]) => {
    const a = document.createElement("article"), p = document.createElement("p");
    const e = document.createElement("span"), s = document.createElement("span");
    e.className = "e"; s.className = "s";
    e.textContent = "↘ " + (d ? d[k]?.entra ?? 0 : "—");
    s.textContent = "↗ " + (d ? d[k]?.sale ?? 0 : "—");
    p.append(e, s);
    a.append(nombre, p);
    return a;
  }));
  const filas = Object.keys(dias).sort().reverse().slice(0, 31).map((fecha) => {
    const tr = document.createElement("tr");
    for (const v of [fecha, ...TIPOS.map(([k]) => par(dias[fecha][k])), par(dias[fecha].total)]) {
      const td = document.createElement("td");
      td.textContent = v;
      tr.append(td);
    }
    tr.style.cursor = "pointer";
    tr.addEventListener("click", () => { $("dia").value = fecha; dibujar(); });
    return tr;
  });
  $("historial").replaceChildren(...filas);
}

// ---------------------------------------------------------------- usuarios
function escucharUsuarios() {
  if (refUsuarios) return;
  refUsuarios = ref(db, "usuarios");
  onValue(refUsuarios, (s) => {
    const lista = Object.entries(s.val() || {}).sort((a, b) => a[1].email.localeCompare(b[1].email));
    $("usuarios").replaceChildren(...lista.map(([uid, u]) => filaUsuario(uid, u)));
  }, (e) => mensaje("n-msg", error(e)));
}

function filaUsuario(uid, u) {
  const tr = document.createElement("tr");
  const correo = document.createElement("td");
  correo.textContent = u.email;
  const rol = document.createElement("select");
  rol.append(new Option("Lector", "lector"), new Option("Administrador", "admin"));
  rol.value = u.rol;
  const activo = document.createElement("input");
  activo.type = "checkbox";
  activo.checked = !!u.activo;
  const fijo = uid === SUPERADMIN;
  rol.disabled = activo.disabled = fijo; // la cuenta principal no se puede degradar
  const cambiar = async (cambio) => {
    try { await update(ref(db, `usuarios/${uid}`), cambio); mensaje("n-msg", "Guardado.", true); }
    catch (e) { mensaje("n-msg", error(e)); }
  };
  rol.addEventListener("change", () => cambiar({ rol: rol.value }));
  activo.addEventListener("change", () => cambiar({ activo: activo.checked }));
  const reset = document.createElement("button");
  reset.className = "sec";
  reset.textContent = "Enviar cambio de contraseña";
  reset.addEventListener("click", async () => {
    try { await sendPasswordResetEmail(auth, u.email); mensaje("n-msg", `Correo enviado a ${u.email}.`, true); }
    catch (e) { mensaje("n-msg", error(e)); }
  });
  const celdas = [correo, rol, activo, reset].map((x) => {
    if (x.tagName === "TD") return x;
    const td = document.createElement("td");
    td.append(x);
    return td;
  });
  tr.append(...celdas);
  return tr;
}

$("f-nuevo").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const email = $("n-email").value.trim(), rol = $("n-rol").value;
  const boton = ev.submitter;
  boton.disabled = true;
  mensaje("n-msg", "Creando…", true);
  try {
    const cred = await createUserWithEmailAndPassword(authCreador, email, $("n-clave").value);
    await set(ref(db, `usuarios/${cred.user.uid}`),
      { email, rol, activo: true, creado: new Date().toISOString() });
    await signOut(authCreador);
    mensaje("n-msg", `Usuario ${email} creado. Pásale la contraseña inicial; puede cambiarla con "Olvidé mi contraseña".`, true);
    $("f-nuevo").reset();
  } catch (e) {
    mensaje("n-msg", error(e));
  } finally {
    boton.disabled = false;
  }
});

// ---------------------------------------------------------------- descargar y borrar (administradores)
$("g-desde").value = $("g-hasta").value = hoy();

function seleccion(todo = false) {
  const cam = $("g-camara").value, desde = $("g-desde").value, hasta = $("g-hasta").value;
  const filas = [];
  for (const c of Object.keys(conteos).sort()) {
    if (cam !== "*" && c !== cam) continue;
    for (const fecha of Object.keys(conteos[c]).sort()) {
      if (todo || ((!desde || fecha >= desde) && (!hasta || fecha <= hasta))) filas.push([c, fecha, conteos[c][fecha]]);
    }
  }
  return filas;
}

function descargar(filas, nombre) {
  if (!filas.length) return mensaje("g-msg", "No hay datos en ese rango.");
  const cab = ["camara", "fecha"];
  for (const [k] of [...TIPOS, ["total"]]) cab.push(`${k}_entran`, `${k}_salen`);
  const lineas = [cab.join(";")];
  for (const [c, fecha, d] of filas) {
    const v = [c, fecha];
    for (const [k] of [...TIPOS, ["total"]]) v.push(d[k]?.entra ?? 0, d[k]?.sale ?? 0);
    lineas.push(v.join(";"));
  }
  // BOM para que Excel en español muestre bien el archivo
  const blob = new Blob(["\ufeff" + lineas.join("\r\n") + "\r\n"], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = nombre;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  mensaje("g-msg", `${filas.length} días descargados.`, true);
}

$("g-csv").addEventListener("click", () => {
  const cam = $("g-camara").value === "*" ? "todas" : $("g-camara").value;
  descargar(seleccion(), `conteo_${cam}_${$("g-desde").value || "inicio"}_a_${$("g-hasta").value || "hoy"}.csv`);
});
$("g-todo").addEventListener("click", () => {
  const cam = $("g-camara").value === "*" ? "todas" : $("g-camara").value;
  descargar(seleccion(true), `conteo_${cam}_historico_${hoy()}.csv`);
});
$("g-borrar").addEventListener("click", async () => {
  const filas = seleccion();
  if (!filas.length) return mensaje("g-msg", "No hay datos en ese rango.");
  const cams = [...new Set(filas.map((f) => f[0]))].join(", ");
  if (!confirm(`¿Borrar ${filas.length} día(s) de ${cams} (${$("g-desde").value} a ${$("g-hasta").value})?\n\n` +
               "Sugerencia: descarga primero el CSV. Esto no se puede deshacer en la página.")) return;
  const ahora = new Date().toISOString(), cambios = {};
  for (const [c, fecha] of filas) {
    cambios[`conteos/${c}/${fecha}`] = null;
    cambios[`borrados/${c}/${fecha}`] = ahora; // la Orange Pi no vuelve a subir lo anterior a este instante
  }
  try {
    await update(ref(db), cambios);
    mensaje("g-msg", `${filas.length} día(s) borrados.`, true);
  } catch (e) {
    mensaje("g-msg", error(e));
  }
});
