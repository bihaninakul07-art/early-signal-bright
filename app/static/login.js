const form = document.querySelector("#login");
const error = document.querySelector("#error");
try { document.documentElement.classList.toggle("light", localStorage.getItem("light") === "1"); } catch (e) {}

fetch("/api/demo").then(r => r.json()).then(d => {
  if (!d.username) return;
  const hint = document.querySelector("#hint");
  hint.textContent = `Demo account: ${d.username} / ${d.password}`;
  hint.hidden = false;
}).catch(() => {});

form.onsubmit = async e => {
  e.preventDefault();
  error.hidden = true;
  try {
    const res = await fetch("/api/login", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(Object.fromEntries(new FormData(form)))});
    if (res.ok) return location.assign("/");
    error.textContent = (await res.json()).detail;
  } catch (err) {
    error.textContent = "Could not reach the server. Try again.";
  }
  error.hidden = false;
};
