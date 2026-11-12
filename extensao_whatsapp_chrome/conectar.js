const formulario = document.querySelector("form");
const campo = document.querySelector("#codigo");
const situacao = document.querySelector("#situacao");

async function atualizar() {
    const { conectado } = await chrome.runtime.sendMessage("estado");
    const { codigo } = await chrome.storage.local.get("codigo");
    situacao.textContent = conectado
        ? "Conectado. Deixe o WhatsApp Web aberto neste perfil do Chrome."
        : codigo
            ? "Aguardando conexão. Abra o Auxiliar e selecione a opção de aba aberta no Chrome."
            : "Na prévia de uma cobrança, selecione a opção de aba aberta no Chrome e clique em Copiar código.";
}

formulario.addEventListener("submit", async evento => {
    evento.preventDefault();
    await chrome.storage.local.set({ codigo: campo.value.toLowerCase() });
    formulario.reset();
    await atualizar();
});

atualizar();
setInterval(atualizar, 1000);
