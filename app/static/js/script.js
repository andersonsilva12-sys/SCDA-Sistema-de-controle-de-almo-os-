document.addEventListener("DOMContentLoaded", function () {
  const campoBusca = document.getElementById("studentSearch");
  if (!campoBusca) return;

  campoBusca.addEventListener("input", function () {
    const termo = campoBusca.value.trim().toLocaleLowerCase("pt-BR");
    document.querySelectorAll("[data-searchable]").forEach(function (linha) {
      linha.hidden = !linha.dataset.searchable.includes(termo);
    });
  });
});
