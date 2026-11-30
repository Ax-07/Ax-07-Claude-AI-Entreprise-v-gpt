"use strict";
const statusNode = document.getElementById("status");
const requests = document.getElementById("requests");
const el = (tag, text) => {const node = document.createElement(tag); node.textContent = text; return node;};
async function load() {
  requests.replaceChildren();
  statusNode.textContent = "Chargement…";
  try {
    const response = await fetch("/api/module-finance", {cache:"no-store"});
    if (!response.ok) throw Error("Session ou registre indisponible");
    const rows = await response.json();
    statusNode.textContent = rows.length ? "Demandes récentes (100 maximum)" : "Aucune demande.";
    for (const row of rows) {
      const card = el("article", "");
      card.append(el("h2", "Demande #" + row.id + " — " + row.status),
                  el("pre", JSON.stringify(row.payload, null, 2)), el("p", "Empreinte : " + row.digest));
      if (row.reservation) card.append(el("pre", JSON.stringify(row.reservation, null, 2)));
      const choices = row.status === "pending" ? ["approve","reject"] : row.status === "approved" ? ["reject"] : [];
      for (const decision of choices) {
        const button = el("button", decision === "approve" ? "Approuver la simulation" : "Refuser / révoquer");
        button.onclick = async () => {
          if (!window.confirm("Confirmer cette décision sur la demande #" + row.id + " ? Aucun effet réel.")) return;
          for (const b of card.querySelectorAll("button")) b.disabled = true;
          try {
            const res = await fetch("/api/module-finance/" + row.id, {method:"POST",
              headers:{"Content-Type":"application/json","X-AI-Studio":"1"},
              body:JSON.stringify({decision,digest:row.digest})});
            if (!res.ok) throw Error("Décision refusée ; actualisez les données.");
            await load();
          } catch (error) {statusNode.textContent = error.message;}
        };
        card.append(button);
      }
      requests.append(card);
    }
  } catch (error) {statusNode.textContent = error.message;}
}
document.getElementById("reload").onclick = load;
load();