"use strict";

(() => {
  const CONFIG = Object.freeze({
    maxErroMetros: 100,        // acima disso, a posição é considerada imprecisa
    timeoutGpsMs: 15000,
    timeoutRedeMs: 8000,
    idioma: "pt-BR",
    apiReverso: "/api/geocode/reverse",   // mesma origem: a API serve esta página
  });

  const el = {
    btnLocal: document.getElementById("btn-localizacao"),
    status: document.getElementById("status"),
    formCep: document.getElementById("form-cep"),
    cep: document.getElementById("cep"),
    btnCep: document.getElementById("btn-cep"),
  };

  function mostrar(mensagem, tipo = "info") {
    el.status.textContent = mensagem;
    el.status.dataset.tipo = tipo;
    el.status.hidden = false;
  }

  function carregando(ativo) {
    el.btnLocal.disabled = ativo;
    el.btnCep.disabled = ativo;
    el.btnLocal.classList.toggle("carregando", ativo);
    el.btnLocal.setAttribute("aria-busy", String(ativo));
  }

  async function buscarJSON(url) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), CONFIG.timeoutRedeMs);
    try {
      const resp = await fetch(url, {
        signal: ctrl.signal,
        headers: { "Accept-Language": CONFIG.idioma },
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      return await resp.json();
    } finally {
      clearTimeout(timer);
    }
  }

  const formatarEndereco = ({ logradouro, bairro, localidade, uf }) =>
    [logradouro, bairro, [localidade, uf].filter(Boolean).join(" - ")]
      .filter(Boolean)
      .join(", ");

  function obterPosicao() {
    return new Promise((resolve, reject) =>
      navigator.geolocation.getCurrentPosition(resolve, reject, {
        enableHighAccuracy: true,
        timeout: CONFIG.timeoutGpsMs,
        maximumAge: 0,
      })
    );
  }

  const MENSAGENS_GPS = {
    1: "Permissão negada. Libere a localização no cadeado da barra de endereço e tente novamente.",
    2: "Não foi possível determinar sua posição. Verifique se a localização do dispositivo está ligada.",
    3: "Tempo esgotado ao obter a localização. Tente novamente.",
  };

  async function usarLocalizacao() {
    if (!("geolocation" in navigator)) {
      return mostrar("Seu navegador não suporta geolocalização. Informe o CEP.", "aviso");
    }
    if (!window.isSecureContext) {
      return mostrar("A geolocalização exige conexão segura (HTTPS ou localhost).", "aviso");
    }

    carregando(true);
    mostrar("Obtendo sua localização…", "info");
    try {
      const { coords } = await obterPosicao();

      if (coords.accuracy > CONFIG.maxErroMetros) {
        const km = Math.max(1, Math.round(coords.accuracy / 1000));
        return mostrar(
          `Localização aproximada (margem de erro de cerca de ${km} km), comum em computadores sem GPS. ` +
          "Para identificar a rua, use o celular com o GPS ligado ou informe seu CEP.",
          "aviso"
        );
      }

      const dados = await buscarJSON(
        `${CONFIG.apiReverso}?lat=${coords.latitude}&lon=${coords.longitude}`
      );
      mostrar(dados.endereco || "Endereço não encontrado para esta posição.",
              dados.endereco ? "sucesso" : "aviso");
    } catch (erro) {
      if (erro && typeof erro.code === "number" && MENSAGENS_GPS[erro.code]) {
        mostrar(MENSAGENS_GPS[erro.code], "erro");
      } else {
        mostrar("Não foi possível buscar o endereço agora. Tente o CEP.", "erro");
      }
    } finally {
      carregando(false);
    }
  }

  const mascararCEP = (valor) => {
    const d = valor.replace(/\D/g, "").slice(0, 8);
    return d.length > 5 ? `${d.slice(0, 5)}-${d.slice(5)}` : d;
  };

  async function buscarCEP(evento) {
    evento.preventDefault();
    const cep = el.cep.value.replace(/\D/g, "");
    if (cep.length !== 8) {
      el.cep.setAttribute("aria-invalid", "true");
      el.cep.focus();
      return mostrar("Informe um CEP válido com 8 dígitos.", "erro");
    }
    el.cep.removeAttribute("aria-invalid");

    carregando(true);
    mostrar("Consultando CEP…", "info");
    try {
      const dados = await buscarJSON(`https://viacep.com.br/ws/${cep}/json/`);
      if (dados.erro) return mostrar("CEP não encontrado.", "erro");
      mostrar(formatarEndereco(dados), "sucesso");
    } catch {
      mostrar("Falha ao consultar o CEP. Verifique sua conexão e tente novamente.", "erro");
    } finally {
      carregando(false);
    }
  }

  el.btnLocal.addEventListener("click", usarLocalizacao);
  el.formCep.addEventListener("submit", buscarCEP);
  el.cep.addEventListener("input", () => { el.cep.value = mascararCEP(el.cep.value); });
})();
