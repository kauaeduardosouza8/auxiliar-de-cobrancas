const origemWhatsApp = "https://web.whatsapp.com";
const enderecoAuxiliar = "ws://127.0.0.1:47983";
const alarme = "reconectar-auxiliar";
const codificador = new TextEncoder();
let conexao;
let conectado = false;

function bytesHex(texto) {
    return Uint8Array.from(texto.match(/../g), byte => parseInt(byte, 16));
}

async function abrirConversa(pedido) {
    const url = new URL(pedido.url);
    if (url.origin !== origemWhatsApp || url.pathname !== "/send" || url.username || url.password || url.hash
        || url.searchParams.size !== 2 || !/^55[1-9]\d{9,10}$/.test(url.searchParams.get("phone") || "")
        || !url.searchParams.get("text")) {
        return "falha";
    }

    const abas = await chrome.tabs.query({ url: `${origemWhatsApp}/*`, windowType: "normal" });
    abas.sort((a, b) => (b.lastAccessed ?? 0) - (a.lastAccessed ?? 0));
    if (!abas.length) return "sem_aba";

    const aba = await chrome.tabs.get(abas[0].id);
    if (!aba.url || new URL(aba.url).origin !== origemWhatsApp) return "sem_aba";
    if (Date.now() >= pedido.ate) return "falha";
    await chrome.tabs.update(aba.id, { url: url.href, active: true });
    chrome.windows.update(aba.windowId, { focused: true }).catch(() => {});
    return "aberto";
}

async function conectar() {
    if (conexao) return;
    const { codigo } = await chrome.storage.local.get("codigo");
    if (conexao || !/^[0-9a-f]{48}$/.test(codigo || "")) return;

    const socket = new WebSocket(enderecoAuxiliar);
    conexao = socket;
    let desafio;
    let chave;
    let mensagens = Promise.resolve();
    const prazo = setTimeout(() => { if (!conectado) socket.close(); }, 4000);
    const atividade = setInterval(() => { if (conectado) socket.send("ping"); }, 15000);

    async function receber(texto) {
        if (socket !== conexao) return;
        if (!desafio) {
            if (!/^[0-9a-f]{32}$/.test(texto)) return socket.close();
            desafio = texto;
            chave = await crypto.subtle.importKey("raw", bytesHex(codigo), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
            const prova = await crypto.subtle.sign("HMAC", chave, codificador.encode(`extensao:${desafio}`));
            socket.send(Array.from(new Uint8Array(prova), byte => byte.toString(16).padStart(2, "0")).join(""));
            return;
        }
        if (!conectado) {
            if (!/^[0-9a-f]{64}$/.test(texto) || !await crypto.subtle.verify("HMAC", chave, bytesHex(texto), codificador.encode(`auxiliar:${desafio}`))) {
                return socket.close();
            }
            conectado = true;
            clearTimeout(prazo);
            return;
        }
        if (texto === "pong") return;

        const pedido = JSON.parse(texto);
        if (typeof pedido?.id !== "string" || !Number.isFinite(pedido.ate)) return;
        const resultado = await abrirConversa(pedido).catch(() => "falha");
        socket.send(JSON.stringify({ id: pedido.id, resultado }));
    }

    socket.onmessage = evento => {
        mensagens = mensagens.then(() => receber(evento.data)).catch(() => socket.close());
    };
    socket.onclose = () => {
        clearTimeout(prazo);
        clearInterval(atividade);
        if (conexao !== socket) return;
        conexao = undefined;
        conectado = false;
        setTimeout(conectar, 3000);
    };
}

chrome.storage.onChanged.addListener((alteracoes, area) => {
    if (area !== "local" || !alteracoes.codigo) return;
    conexao?.close();
    conexao = undefined;
    conectado = false;
    conectar();
});
chrome.runtime.onMessage.addListener((mensagem, remetente, responder) => {
    if (remetente.url !== chrome.runtime.getURL("conectar.html") || mensagem !== "estado") return;
    conectar();
    responder({ conectado });
});
chrome.alarms.onAlarm.addListener(evento => { if (evento.name === alarme) conectar(); });
chrome.alarms.create(alarme, { periodInMinutes: 0.5 });
conectar();
