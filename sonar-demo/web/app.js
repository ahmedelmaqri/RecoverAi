// Front-end de VulnApp — VULNÉRABILITÉS VOLONTAIRES (TP SAST)

// [VULN] XSS basé sur le DOM : le paramètre d'URL est injecté via innerHTML
function showWelcome() {
  const params = new URLSearchParams(window.location.search);
  const name = params.get("name");
  document.getElementById("welcome").innerHTML = "Bienvenue " + name;
}

// [VULN] Exécution de code dynamique avec eval
function calculate(expression) {
  return eval(expression);
}

// [VULN] Jeton stocké dans localStorage + mot de passe codé en dur
const password = "SuperSecret2026";
localStorage.setItem("token", "Bearer " + password);

// [BAD] Comparaison faible et variable inutilisée
function isEmpty(value) {
  var unused = 42;
  return value == null || value == "";
}

// [VULN] Redirection ouverte
function redirect() {
  const target = new URLSearchParams(window.location.search).get("next");
  window.location.href = target;
}

showWelcome();
