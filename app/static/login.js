const form = document.querySelector("#login");
const error = document.querySelector("#error");
try { document.documentElement.classList.toggle("light", localStorage.getItem("light") === "1"); } catch (e) {}

fetch("/api/demo").then(r => r.json()).then(d => {
  if (!d.username) return;
  const hint = document.querySelector("#hint");
  hint.textContent = `Demo account: ${d.username} / ${d.password}`;
  hint.hidden = false;
  const button = document.createElement("button");
  button.type = "button";
  button.id = "usedemo";
  button.className = "pill";
  button.textContent = "Sign in with demo account";
  hint.after(button);
  button.onclick = () => {
    form.elements.username.value = d.username;
    form.elements.password.value = d.password;
    form.requestSubmit();
  };
}).catch(() => {});

form.onsubmit = async e => {
  e.preventDefault();
  error.hidden = true;
  try {
    const res = await fetch("/api/login", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({username: form.elements.username.value.trim(), password: form.elements.password.value})});
    if (res.ok) return location.assign("/");
    error.textContent = (await res.json()).detail;
  } catch (err) {
    error.textContent = "Could not reach the server. Try again.";
  }
  error.hidden = false;
};
