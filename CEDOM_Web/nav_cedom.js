/**
 * ============================================================================
 * BARRA DE NAVEGAÇÃO GLOBAL UNIFICADA — PORTAL DE SISTEMAS CEDOM (2026)
 * Conecta todas as páginas do ecossistema com detecção automática de página
 * ativa, cálculo dinâmico de caminhos relativos e ocultação na impressão.
 * ============================================================================
 */
(function () {
  const SISTEMAS = [
    {
      id: "portal",
      grupo: "Início",
      icone: "home",
      curto: "Portal Central",
      titulo: "Portal Central de Sistemas CEDOM",
      path: "index.html",
      cor: "#15803d"
    },
    {
      id: "bd",
      grupo: "Bancos de Dados",
      icone: "database",
      curto: "BD Geral (1.267)",
      titulo: "Banco de Dados Geral (Alunos, AEE e Servidores)",
      path: "02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/Sistema_BD_CEDOM_2026.html",
      cor: "#15803d",
      // Visões internas: abertas pela âncora (#id); "btn" é a aba da página que fica ativa
      sub: [
        { id: "alunos", curto: "Alunos e Contatos", btn: "tabBtnAlunos" },
        { id: "aee", curto: "Alunos AEE", btn: "tabBtnAee" },
        { id: "turmas", curto: "Resumo das Turmas", btn: "tabBtnTurmas" },
        { id: "servidores", curto: "Servidores / Modulação", btn: "tabBtnServidores" },
        { id: "professores", curto: "Professores por Turma", btn: "tabBtnGradeDocente" }
      ]
    },
    {
      id: "chromebooks",
      grupo: "Bancos de Dados",
      icone: "laptop",
      curto: "Chromebooks",
      titulo: "Controle de Chromebooks e Seriais (9º Ano)",
      path: "7_Dados_Equipamentos/1_ChromeBooks/Painel_Chromebooks_CEDOM.html",
      cor: "#dc2626",
      sub: [
        { id: "alunos", curto: "Alunos", btn: "tabBtnAlunos" },
        { id: "pendentes", curto: "Entregues / Não devolvidos", btn: "tabBtnPendentes" },
        { id: "sem-carregador", curto: "Devolvidos s/ carregador", btn: "tabBtnSemCarg" },
        { id: "devolvidos", curto: "Devolvidos OK", btn: "tabBtnDevolvidosOk" },
        { id: "inventario", curto: "Inventário por serial", btn: "tabBtnInventario" }
      ]
    },
    {
      id: "inventario2026",
      grupo: "Bancos de Dados",
      icone: "box",
      curto: "Inventário 2026",
      titulo: "Ficha de Apuração de Inventário 2026 (74 Páginas A4 Paisagem)",
      path: "7_Dados_Equipamentos/2_Inventário/FICHA_DE_APURACAO_DE_INVENTARIO_2026.html",
      cor: "#d97706"
    },
    {
      id: "ponto",
      grupo: "Frequência & Diários",
      icone: "clock",
      curto: "Folha de Ponto",
      titulo: "Ficha de Frequência Mensal Individual (Folha de Ponto A4 Paisagem)",
      path: "02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/Gerador_Folha_Ponto_CEDOM_2026.html",
      altMatch: "Folha_de_Ponto_Oficial_CEDOM_A4_Paisagem.html",
      cor: "#0284c7"
    },
    {
      id: "diario",
      grupo: "Frequência & Diários",
      icone: "book",
      curto: "Diário Escolar",
      titulo: "Gerador de Diário Escolar Padronizado A4 (50 Linhas)",
      path: "02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/Gerador_Diario_Escolar_CEDOM_2026.html",
      cor: "#2563eb"
    },
    {
      id: "provas",
      grupo: "Frequência & Diários",
      icone: "pen",
      curto: "Assinatura Provas",
      titulo: "Folha de Assinaturas para Provas e Simulados (A4 Retrato)",
      path: "02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/Gerador_Folha_Assinatura_Provas_CEDOM_2026.html",
      cor: "#2563eb"
    },
    {
      id: "tre",
      grupo: "Frequência & Diários",
      icone: "vote",
      curto: "Dispensa TRE",
      titulo: "Controle de Dispensa por Serviço Eleitoral (TRE) com Aviso de Vencimento",
      path: "02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/Controle_Dispensa_TRE_CEDOM_2026.html",
      cor: "#7c3aed"
    },
    {
      id: "ta9",
      grupo: "Matrículas & AEE",
      icone: "cap",
      curto: "TA 9º Ano",
      titulo: "Comunicados de Transferência Automática (9º Ano — Hélio Roriz)",
      path: "02_Secretaria_e_Matriculas/01_Renovacao_Matricula/Comunicados_TA_9Ano_CEDOM_2026.html",
      cor: "#d97706"
    },
    {
      id: "renovacao",
      grupo: "Matrículas & AEE",
      icone: "file-check",
      curto: "Renovação 6º-8º",
      titulo: "Comunicados de Renovação de Matrícula (6º ao 8º Ano)",
      path: "02_Secretaria_e_Matriculas/01_Renovacao_Matricula/Renovacao_Turmas_2026.html",
      cor: "#d97706"
    },
    {
      id: "dashboard",
      grupo: "Pedagógico",
      icone: "monitor",
      curto: "Resultados 2026",
      titulo: "Dashboard de Resultados Escolares CEDOM (2026)",
      path: "03_Pedagogico_e_Planejamento/Dashboard_Resultados_CEDOM_2026.html",
      cor: "#1351B4"
    },
    {
      id: "aprovados2027",
      grupo: "Pedagógico",
      icone: "file-check",
      curto: "Resultado 2027",
      titulo: "Relatório de Aprovados e Reprovados 2027 (50 Linhas por Turma)",
      path: "03_Pedagogico_e_Planejamento/02_Conselho_de_Classe_e_Atas/Relatorio_Aprovados_Reprovados_2027_CEDOM.html",
      cor: "#15803d"
    },
    {
      id: "eletivas2026",
      grupo: "Pedagógico",
      icone: "puzzle",
      curto: "Eletivas 2026",
      titulo: "Pesquisa de Eletivas & Modelo Qualitativo CEDOM (2026)",
      path: "03_Pedagogico_e_Planejamento/Painel_Eletivas_CEDOM_2026.html",
      cor: "#15803d"
    },
    {
      id: "aee",
      grupo: "Matrículas & AEE",
      icone: "puzzle",
      curto: "Horário AEE",
      titulo: "Relatório e Proposta de Horário AEE 2026",
      path: "01_AEE_Educacao_Especial/02_Horarios_e_Modulacao/Relatorio_Proposta_Horario_AEE_2026.html",
      cor: "#7c3aed"
    },
    {
      id: "timbrado",
      grupo: "Modelos",
      icone: "file",
      curto: "Timbrado Oficial",
      titulo: "Template de Documento Oficial Timbrado CEDOM",
      path: "04_Modelos_e_Templates_HTML/1_Templates_HTML/Template_Timbrado_CEDOM.html",
      cor: "#475569"
    },
    {
      id: "cardapio",
      grupo: "Modelos",
      icone: "monitor",
      curto: "Cardápio / Placar",
      titulo: "Placar Eletrônico e Editor de Cardápio Semanal CEDOM (1920x1080)",
      path: "04_Modelos_e_Templates_HTML/3_Modelo_Cardápio/Placar_Cardapio_CEDOM.html",
      cor: "#0B6D2E"
    }
  ];

  // Ícones SVG de traço (substituem os emojis)
  const ICONES = {
    "home": '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/><path d="M10 20v-6h4v6"/>',
    "database": '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6"/><path d="M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
    "laptop": '<rect x="4" y="5" width="16" height="11" rx="2"/><path d="M2 20h20"/>',
    "box": '<path d="M21 8l-9-5-9 5v8l9 5 9-5V8z"/><path d="M3 8l9 5 9-5"/><path d="M12 13v8"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "book": '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5z"/><path d="M19 19v2H6a2 2 0 0 1-2-2"/>',
    "pen": '<path d="M4 20l1-4L16.5 4.5a2 2 0 0 1 3 3L8 19l-4 1z"/><path d="M14 7l3 3"/>',
    "vote": '<rect x="3" y="14" width="18" height="7" rx="1.5"/><path d="M7 14l-1-5 7-5 5 5-1 5"/><path d="M10 9l3 3"/>',
    "cap": '<path d="M2 9l10-5 10 5-10 5L2 9z"/><path d="M6 11.5V16c0 1.5 2.7 3 6 3s6-1.5 6-3v-4.5"/>',
    "file-check": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z"/><path d="M14 3v5h5"/><path d="M9 14l2 2 4-4"/>',
    "puzzle": '<path d="M10 4a2 2 0 1 1 4 0v2h4a1 1 0 0 1 1 1v4h-2a2 2 0 1 0 0 4h2v4a1 1 0 0 1-1 1h-4v-2a2 2 0 1 0-4 0v2H6a1 1 0 0 1-1-1v-4h2a2 2 0 1 0 0-4H5V7a1 1 0 0 1 1-1h4V4z"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h6"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    "shield": '<path d="M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6l8-3z"/><path d="M9 12l2 2 4-4"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "unlock": '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/>',
    "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 8v5"/><circle cx="12" cy="16.5" r=".6"/>',
    "logout": '<path d="M9 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h3"/><path d="M16 8l4 4-4 4"/><path d="M20 12H9"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>'
  };
  // O portal (index.html) monta os mesmos sublinks a partir desta lista
  window.CEDOM_SISTEMAS = SISTEMAS;

  function svgIcone(nome, tam) {
    const t = tam || 14;
    return '<svg width="' + t + '" height="' + t + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" style="flex:none">' + (ICONES[nome] || "") + "</svg>";
  }

  // Descobre o prefixo relativo até a raiz do projeto a partir da tag <script src="...nav_cedom.js">
  function obterPrefixoRaiz() {
    const scripts = document.getElementsByTagName("script");
    for (let i = 0; i < scripts.length; i++) {
      const src = scripts[i].getAttribute("src") || "";
      if (src.indexOf("nav_cedom.js") !== -1) {
        return src.replace("nav_cedom.js", "");
      }
    }
    return "";
  }

  function detectarPaginaAtual() {
    const url = decodeURIComponent(window.location.pathname).replace(/\\/g, "/");
    for (const s of SISTEMAS) {
      const fileName = s.path.split("/").pop();
      if (url.endsWith("/" + fileName) || url.endsWith(fileName)) {
        return s;
      }
      if (s.altMatch && url.indexOf(s.altMatch) !== -1) {
        return s;
      }
    }
    if (url.endsWith("/") || url.endsWith("/Livre")) {
      return SISTEMAS[0];
    }
    return SISTEMAS[0];
  }

  // ==========================================================================
  // 1. HTTPS E AUTENTICAÇÃO
  // A senha NÃO fica no navegador: quando publicado, o servidor confere a sessão
  // (login pessoal + papel: leitura, coordenação, secretaria ou direção) antes de entregar
  // qualquer arquivo, e a API confere o papel em cada alteração.
  // ==========================================================================
  const NO_SERVIDOR = window.location.protocol === "http:" || window.location.protocol === "https:";
  const NOMES_PAPEL = { leitura: "Leitura", coordenacao: "Coordenação", secretaria: "Secretaria", direcao: "Direção" };
  window.CEDOM_NOMES_PAPEL = NOMES_PAPEL;

  function irParaLogin() {
    const volta = window.top.location.pathname + window.top.location.search;
    window.top.location.href = "/login.html?volta=" + encodeURIComponent(volta);
  }

  // Quem está usando o sistema. As páginas podem esperar por window.CedomSessao.
  window.CEDOM_SESSAO = null;
  window.CedomSessao = !NO_SERVIDOR
    ? Promise.resolve(null)
    : fetch("/api/auth/eu", { credentials: "same-origin", cache: "no-store" })
        .then((r) => {
          if (r.status === 401) {
            irParaLogin();
            return null;
          }
          return r.ok ? r.json() : null;
        })
        .then((eu) => {
          window.CEDOM_SESSAO = eu;
          window.dispatchEvent(new CustomEvent("cedom-sessao", { detail: eu }));
          return eu;
        })
        .catch(() => null);

  window.cedomPode = function (permissao) {
    const eu = window.CEDOM_SESSAO;
    return !!(eu && Array.isArray(eu.permissoes) && eu.permissoes.indexOf(permissao) !== -1);
  };

  // Páginas que o papel abre (a lista vem do servidor, que confere de novo a cada pedido).
  // Caminho relativo à raiz do site; regra terminando em "/" vale a pasta inteira; null = tudo.
  window.cedomPodeAbrir = function (caminho) {
    const eu = window.CEDOM_SESSAO;
    if (!eu || !Array.isArray(eu.paginas)) return true;
    const rel = String(caminho || "").split("#")[0].split("?")[0].replace(/^\/+/, "");
    return eu.paginas.some((r) => rel === r || (r.endsWith("/") && rel.startsWith(r)));
  };

  // Se estiver publicado em domínio web via HTTP, força redirecionamento para HTTPS
  if (
    window.location.protocol === "http:" &&
    window.location.hostname &&
    window.location.hostname !== "localhost" &&
    window.location.hostname !== "127.0.0.1" &&
    !/^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[0-1])\.)/.test(window.location.hostname) &&
    window.location.hostname.indexOf(".") !== -1 &&
    !window.location.hostname.endsWith(".local")
  ) {
    window.location.replace("https://" + window.location.host + window.location.pathname + window.location.search);
  }

  // "Sair"/"Bloquear": encerra a sessão no servidor e volta para a tela de login.
  window.bloquearSessaoCedom = async function () {
    if (!NO_SERVIDOR) {
      window.location.reload();
      return;
    }
    try {
      await fetch("/api/auth/sair", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: "{}"
      });
    } catch (e) {}
    window.top.location.href = "/login.html";
  };

  function preencherSessaoNaBarra(eu) {
    const alvo = document.getElementById("cgn-sessao");
    if (!alvo || !eu) return;
    alvo.textContent = "";
    alvo.title = "Conectado como " + eu.login;
    alvo.appendChild(document.createRange().createContextualFragment(svgIcone("lock", 12)));
    alvo.appendChild(document.createTextNode(" " + eu.nome + " · " + (NOMES_PAPEL[eu.papel] || eu.papel)));
    const direita = alvo.parentNode;
    if (eu.papel === "leitura" && !document.getElementById("cgn-leitura")) {
      const aviso = document.createElement("span");
      aviso.id = "cgn-leitura";
      aviso.className = "cgn-pill cgn-pill-aviso";
      aviso.textContent = "Somente leitura: alterações não são salvas";
      direita.insertBefore(aviso, alvo.nextSibling);
    }
    const prefixo = obterPrefixoRaiz();
    // Some com os atalhos de páginas que este papel não abre
    const nav = document.getElementById("cedom-global-nav");
    if (nav) {
      nav.querySelectorAll("[data-cgn-path]").forEach((el) => {
        if (!window.cedomPodeAbrir(el.dataset.cgnPath)) el.remove();
      });
      nav.querySelectorAll("optgroup").forEach((g) => { if (!g.children.length) g.remove(); });
      nav.querySelectorAll(".cgn-sep").forEach((sep) => {
        const ant = sep.previousElementSibling;
        if (!ant || ant.classList.contains("cgn-sep") || !sep.nextElementSibling) sep.remove();
      });
      const backup = document.getElementById("cgn-backup");
      if (backup && !window.cedomPode("editar")) backup.remove();
    }
    const minhaSenha = document.createElement("a");
    minhaSenha.className = "cgn-pill cgn-pill-link";
    minhaSenha.href = "/login.html?minha_senha=1";
    minhaSenha.textContent = "Minha senha";
    direita.insertBefore(minhaSenha, alvo.nextSibling);
    if (window.cedomPode("administrar")) {
      const admin = document.createElement("a");
      admin.className = "cgn-pill cgn-pill-link";
      admin.href = prefixo + "08_Administracao/Usuarios_e_Historico_CEDOM.html";
      admin.textContent = "Usuários e histórico";
      direita.insertBefore(admin, alvo.nextSibling);
    }
  }

  function injetarBarraGlobal() {
    // Dentro de um iframe, ou em páginas com menu próprio (CEDOM_SEM_BARRA), não duplicar a barra.
    // No iframe do portal só entram os sublinks da página, para trocar de visão sem abrir o menu.
    if (window.self !== window.top || window.CEDOM_SEM_BARRA) {
      if (window.self !== window.top) injetarSublinks(detectarPaginaAtual());
      return;
    }
    if (document.getElementById("cedom-global-nav")) return;

    const prefixo = obterPrefixoRaiz();
    const atual = detectarPaginaAtual();

    const style = document.createElement("style");
    style.textContent = `
      #cedom-global-nav {
        background: #ffffff;
        color: #1c1917;
        border-bottom: 1px solid #e7e5e4;
        padding: 7px 16px;
        font-family: "Segoe UI", system-ui, Calibri, Arial, sans-serif;
        font-size: 12px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        flex-wrap: wrap;
        z-index: 9999;
        position: relative;
      }
      .cgn-left {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }
      .cgn-brand {
        font-weight: 600;
        font-size: 11px;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: #15803d;
        background: #f0fdf4;
        border: 1px solid #bbf7d0;
        padding: 3px 8px;
        border-radius: 5px;
        white-space: nowrap;
        display: inline-flex;
        align-items: center;
        gap: 5px;
      }
      .cgn-links {
        display: flex;
        align-items: center;
        gap: 2px;
        flex-wrap: wrap;
      }
      .cgn-link {
        color: #44403c;
        text-decoration: none;
        padding: 4px 8px;
        border-radius: 6px;
        font-weight: 500;
        font-size: 12px;
        display: inline-flex;
        align-items: center;
        gap: 5px;
        border: 1px solid transparent;
        transition: background 0.15s ease, color 0.15s ease;
        white-space: nowrap;
      }
      .cgn-link svg { color: #78716c; }
      .cgn-link:hover {
        background: #f5f5f4;
        color: #1c1917;
      }
      .cgn-link.active {
        background: #f0fdf4;
        color: #15803d;
        font-weight: 600;
      }
      .cgn-link.active svg { color: #15803d; }
      .cgn-sep {
        width: 1px;
        height: 14px;
        background: #e7e5e4;
        margin: 0 3px;
      }
      .cgn-right {
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .cgn-pill {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        font-size: 11px;
        font-weight: 600;
        padding: 3px 7px;
        border-radius: 5px;
        text-decoration: none;
        white-space: nowrap;
      }
      .cgn-pill-sessao { color: #15803d; background: #f0fdf4; border: 1px solid #bbf7d0; }
      .cgn-pill-aviso { color: #92400e; background: #fffbeb; border: 1px solid #fde68a; }
      .cgn-pill-link { color: #1c1917; background: #ffffff; border: 1px solid #e7e5e4; }
      .cgn-pill-tempo { color: #57534e; background: #ffffff; border: 1px solid #e7e5e4; font-variant-numeric: tabular-nums; }
      .cgn-pill-tempo:empty { display: none; }
      .cgn-pill-tempo.cgn-pill-aviso { color: #92400e; background: #fffbeb; border-color: #fde68a; }
      .cgn-pill-link:hover { background: #f5f5f4; }
      .cgn-select {
        background: #ffffff;
        color: #1c1917;
        border: 1px solid #e7e5e4;
        border-radius: 6px;
        padding: 4px 8px;
        font-size: 12px;
        font-weight: 500;
        cursor: pointer;
      }
      .cgn-btn {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        background: #ffffff;
        color: #1c1917;
        border: 1px solid #e7e5e4;
        border-radius: 6px;
        padding: 4px 9px;
        font-size: 11.5px;
        font-weight: 500;
        cursor: pointer;
      }
      .cgn-btn-verde { color: #15803d; border-color: #bbf7d0; font-weight: 600; }
      /* Celular: só o seletor de páginas (os 16 links não cabem) e alvos de toque de 44px */
      @media (max-width: 768px) {
        #cedom-global-nav { padding: 8px 12px; gap: 8px; justify-content: flex-start; }
        .cgn-links { display: none; }
        /* Os itens da direita passam a ser itens da própria barra: marca e botões na 1ª linha, seletor na 2ª */
        .cgn-right { display: contents; }
        #cgn-sessao { margin-left: auto; }
        .cgn-select {
          order: 10;
          flex: 1 1 100%;
          width: 100%;
          min-width: 0;
          max-width: 100%;
          min-height: 44px;
          font-size: 16px;
        }
        .cgn-btn, .cgn-pill-link { min-height: 44px; padding: 0 12px; font-size: 13px; }
        #cgn-sessao { max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
      }
      @media print {
        #cedom-global-nav {
          display: none !important;
        }
      }
    `;
    document.head.appendChild(style);

    let linksHtml = "";
    let ultimoGrupo = "";
    SISTEMAS.forEach((s) => {
      if (ultimoGrupo && ultimoGrupo !== s.grupo) {
        linksHtml += `<span class="cgn-sep"></span>`;
      }
      ultimoGrupo = s.grupo;
      const isAtivo = atual && atual.id === s.id;
      const href = prefixo + s.path;
      linksHtml += `<a href="${href}" data-cgn-path="${s.path}" class="cgn-link ${isAtivo ? "active" : ""}" title="${s.titulo}">${svgIcone(s.icone, 14)} ${s.curto}</a>`;
    });

    // Agrupa opções no seletor rápido
    const grupos = {};
    SISTEMAS.forEach((s) => {
      if (!grupos[s.grupo]) grupos[s.grupo] = [];
      grupos[s.grupo].push(s);
    });

    let optionsHtml = "";
    Object.keys(grupos).forEach((g) => {
      optionsHtml += `<optgroup label="${g}">`;
      grupos[g].forEach((s) => {
        const ehAtual = atual && atual.id === s.id;
        const subAtual = ehAtual && s.sub ? subAtiva(s) : null;
        optionsHtml += `<option data-cgn-path="${s.path}" value="${prefixo + s.path}" ${ehAtual && !subAtual ? "selected" : ""}>${s.titulo}</option>`;
        (s.sub || []).forEach((v) => {
          const sel = subAtual && subAtual.id === v.id ? "selected" : "";
          optionsHtml += `<option data-cgn-path="${s.path}" value="${prefixo + s.path}#${v.id}" ${sel}>\u00a0\u00a0\u21b3 ${v.curto}</option>`;
        });
      });
      optionsHtml += `</optgroup>`;
    });

    const nav = document.createElement("nav");
    nav.id = "cedom-global-nav";
    nav.innerHTML = `
      <div class="cgn-left">
        <span class="cgn-brand">CEDOM</span>
        <div class="cgn-links">${linksHtml}</div>
      </div>
      <div class="cgn-right">
        <span id="cgn-sessao" class="cgn-pill cgn-pill-sessao" title="Sessão autenticada">${svgIcone("lock", 12)} ${NO_SERVIDOR ? "Conectando..." : "Modo local"}</span>
        ${NO_SERVIDOR ? '<span id="cgn-tempo" class="cgn-pill cgn-pill-tempo"></span>' : ""}
        <select class="cgn-select" title="Ir rapidamente para qualquer página do sistema" onchange="if(this.value) window.location.href=this.value">
          ${optionsHtml}
        </select>
        <button id="cgn-backup" class="cgn-btn cgn-btn-verde" onclick="window.CedomSync && window.CedomSync.baixarBackup()" title="Baixar backup completo dos dados lançados (JSON)">${svgIcone("download", 13)} Backup</button>
        <button class="cgn-btn" onclick="window.bloquearSessaoCedom()" title="Encerrar sessão e bloquear tela">${svgIcone("logout", 13)} Sair</button>
      </div>
    `;

    document.body.insertBefore(nav, document.body.firstChild);
    window.CedomSessao.then(preencherSessaoNaBarra);
    injetarSublinks(atual);
  }

  // Sublinks: visões internas da página atual (ex.: BD Geral › Alunos AEE), abertas pela âncora.
  // A visão ativa é a aba que a própria página marcou com .active (vale também para cliques nos cards).
  function subAtiva(s) {
    const porHash = s.sub.find((v) => "#" + v.id === window.location.hash);
    const porAba = s.sub.find((v) => {
      const b = document.getElementById(v.btn);
      return b && b.classList.contains("active");
    });
    return porAba || porHash || null;
  }

  function injetarSublinks(atual) {
    if (!atual || !atual.sub || document.getElementById("cedom-sublinks")) return;
    if (!document.getElementById("cedom-sublinks-css")) {
      const css = document.createElement("style");
      css.id = "cedom-sublinks-css";
      css.textContent = `
        #cedom-sublinks {
          display: flex; gap: 4px; overflow-x: auto; padding: 6px 16px;
          background: #fafaf9; border-bottom: 1px solid #e7e5e4;
          font-family: "Segoe UI", system-ui, Calibri, Arial, sans-serif; font-size: 12.5px;
          scrollbar-width: thin; position: relative; z-index: 9998;
        }
        #cedom-sublinks a {
          flex: none; color: #44403c; text-decoration: none; padding: 5px 10px; border-radius: 6px;
          border: 1px solid transparent; font-weight: 500; white-space: nowrap;
        }
        #cedom-sublinks a:hover { background: #f5f5f4; }
        #cedom-sublinks a.active { background: #f0fdf4; color: #15803d; border-color: #bbf7d0; font-weight: 600; }
        @media (max-width: 768px) {
          #cedom-sublinks { padding: 6px 12px; }
          #cedom-sublinks a { min-height: 40px; display: inline-flex; align-items: center; font-size: 14px; }
        }
        @media print { #cedom-sublinks { display: none !important; } }
      `;
      document.head.appendChild(css);
    }
    const barra = document.createElement("nav");
    barra.id = "cedom-sublinks";
    barra.setAttribute("aria-label", "Visões de " + atual.curto);
    barra.innerHTML = atual.sub.map((v) => `<a href="#${v.id}" data-sub="${v.id}">${v.curto}</a>`).join("");
    const global = document.getElementById("cedom-global-nav");
    if (global) global.after(barra);
    else document.body.insertBefore(barra, document.body.firstChild);

    const marcar = () => {
      const ativa = subAtiva(atual) || atual.sub[0];
      barra.querySelectorAll("a").forEach((a) => {
        const on = a.dataset.sub === ativa.id;
        a.classList.toggle("active", on);
        if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
        // No celular a faixa rola para o lado: traz a visão ativa para dentro da tela
        if (on && (a.offsetLeft < barra.scrollLeft || a.offsetLeft + a.offsetWidth > barra.scrollLeft + barra.clientWidth)) {
          barra.scrollLeft = Math.max(0, a.offsetLeft - 12);
        }
      });
      const sel = global && global.querySelector(".cgn-select");
      if (sel) {
        const op = [...sel.options].find((o) => o.value.endsWith("#" + ativa.id));
        if (op) sel.value = op.value;
      }
    };
    marcar();
    window.addEventListener("hashchange", () => setTimeout(marcar, 0));
    document.addEventListener("click", () => setTimeout(marcar, 0));
    window.addEventListener("load", marcar);
  }

  // ==========================================================================
  // 4. CAPTURADOR LOCAL E SINCRONIZADOR EM REDE (JSON CONGREGADO)
  // ==========================================================================
  const SYNC_KEYS = {
    tre: "cedom_dispensa_tre_v2",
    treV1: "cedom_dispensa_tre_v1",
    treCfg: "cedom_dispensa_tre_cfg_v1",
    ponto: "cedom_folha_ponto_dias_especiais",
    chromebooks: "cedom_chromebooks_overrides_v1",
    cardapio: "cedom_cardapio_placar_v1"
  };

  function lerJsonLocal(chave, padrao) {
    try {
      const v = localStorage.getItem(chave);
      return v ? JSON.parse(v) : padrao;
    } catch (e) {
      return padrao;
    }
  }

  function coletarEstadoLocal() {
    let tre = lerJsonLocal(SYNC_KEYS.tre, []);
    if ((!Array.isArray(tre) || !tre.length) && localStorage.getItem(SYNC_KEYS.treV1)) {
      const v1 = lerJsonLocal(SYNC_KEYS.treV1, []);
      if (Array.isArray(v1) && v1.length) {
        tre = v1.map((r) => ({
          id: r.id,
          nome: r.nome,
          cargo: r.cargo,
          funcao: r.funcao,
          eleicao: r.eleicao,
          diasConv: r.diasConv,
          diasDisp: r.diasDisp,
          prazo: r.prazo,
          status: r.status === "Cancelado" ? "Cancelado" : "Ativo",
          obs: r.obs || "",
          dias: Array.isArray(r.dias) ? r.dias : []
        }));
      }
    }
    return {
      tre_registros: Array.isArray(tre) ? tre : [],
      tre_cfg: lerJsonLocal(SYNC_KEYS.treCfg, null),
      folha_ponto_dias_especiais: lerJsonLocal(SYNC_KEYS.ponto, []),
      chromebooks_overrides: lerJsonLocal(SYNC_KEYS.chromebooks, {}),
      cardapio_placar: lerJsonLocal(SYNC_KEYS.cardapio, null)
    };
  }

  function aplicarEstadoCongregado(estado) {
    if (!estado || typeof estado !== "object") return;
    try {
      if (Array.isArray(estado.tre_registros)) {
        localStorage.setItem(SYNC_KEYS.tre, JSON.stringify(estado.tre_registros));
      }
      if (estado.tre_cfg && typeof estado.tre_cfg === "object") {
        localStorage.setItem(SYNC_KEYS.treCfg, JSON.stringify(estado.tre_cfg));
      }
      if (Array.isArray(estado.folha_ponto_dias_especiais)) {
        localStorage.setItem(SYNC_KEYS.ponto, JSON.stringify(estado.folha_ponto_dias_especiais));
      }
      if (estado.chromebooks_overrides && typeof estado.chromebooks_overrides === "object") {
        localStorage.setItem(SYNC_KEYS.chromebooks, JSON.stringify(estado.chromebooks_overrides));
      }
      if (estado.cardapio_placar && typeof estado.cardapio_placar === "object") {
        localStorage.setItem(SYNC_KEYS.cardapio, JSON.stringify(estado.cardapio_placar));
      }
    } catch (e) {}
    window.dispatchEvent(new CustomEvent("cedom-sync-ready", { detail: estado }));
  }

  function mesclarLocalComBase(base, local) {
    const est = Object.assign({
      versao: 1,
      atualizado_em: new Date().toISOString(),
      tre_registros: [],
      tre_cfg: { prazoPadrao: 30, maxDia: 3, aviso: 1, ano: 2026 },
      tre_excluidos: [],
      folha_ponto_dias_especiais: [],
      folha_ponto_excluidos: [],
      chromebooks_overrides: {},
      cardapio_placar: null,
      historico_maquinas: {}
    }, base || {});

    const exclTre = new Set(Array.isArray(est.tre_excluidos) ? est.tre_excluidos.map(String) : []);
    const mapaTre = {};
    (Array.isArray(est.tre_registros) ? est.tre_registros : []).forEach((r) => {
      if (r && r.id && !exclTre.has(String(r.id))) mapaTre[String(r.id)] = r;
    });
    (Array.isArray(local.tre_registros) ? local.tre_registros : []).forEach((r) => {
      if (!r || !r.id || exclTre.has(String(r.id))) return;
      const id = String(r.id);
      if (!mapaTre[id] || (Array.isArray(r.dias) && (!Array.isArray(mapaTre[id].dias) || r.dias.length > mapaTre[id].dias.length))) {
        mapaTre[id] = r;
      }
    });
    est.tre_registros = Object.values(mapaTre);

    if (local.tre_cfg && typeof local.tre_cfg === "object" && !est.tre_cfg) {
      est.tre_cfg = local.tre_cfg;
    }

    const exclPonto = new Set(Array.isArray(est.folha_ponto_excluidos) ? est.folha_ponto_excluidos.map(String) : []);
    const mapaPonto = {};
    (Array.isArray(est.folha_ponto_dias_especiais) ? est.folha_ponto_dias_especiais : []).forEach((d) => {
      if (d && d.ano && d.mes && d.dia) {
        const k = `${d.ano}-${d.mes}-${d.dia}`;
        if (!exclPonto.has(k)) mapaPonto[k] = d;
      }
    });
    (Array.isArray(local.folha_ponto_dias_especiais) ? local.folha_ponto_dias_especiais : []).forEach((d) => {
      if (d && d.ano && d.mes && d.dia) {
        const k = `${d.ano}-${d.mes}-${d.dia}`;
        if (!exclPonto.has(k) && !mapaPonto[k]) mapaPonto[k] = d;
      }
    });
    est.folha_ponto_dias_especiais = Object.values(mapaPonto);

    est.chromebooks_overrides = Object.assign({}, est.chromebooks_overrides || {}, local.chromebooks_overrides || {});
    if (!est.cardapio_placar && local.cardapio_placar) {
      est.cardapio_placar = local.cardapio_placar;
    }
    return est;
  }

  function carregarScriptCongregadoLocal() {
    return new Promise((resolve) => {
      if (window.CEDOM_DADOS_CONGREGADOS) {
        resolve(window.CEDOM_DADOS_CONGREGADOS);
        return;
      }
      try {
        const s = document.createElement("script");
        s.src = calcularPrefixoRaiz() + "dados_congregados_cedom.js";
        s.onload = () => resolve(window.CEDOM_DADOS_CONGREGADOS || null);
        s.onerror = () => resolve(null);
        (document.head || document.documentElement).appendChild(s);
      } catch (e) {
        resolve(null);
      }
    });
  }

  async function requisitarSync(payload) {
    const urls = (window.location.protocol === "http:" || window.location.protocol === "https:")
      ? ["/api/dados-congregados"]
      : [
          "https://localhost:8443/api/dados-congregados",
          "https://DESKTOP-Q7QD9SC:8443/api/dados-congregados",
          "https://10.0.0.194:8443/api/dados-congregados"
        ];

    for (let i = 0; i < urls.length; i++) {
      try {
        const resp = await fetch(urls[i], {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (resp.ok) {
          const estado = await resp.json();
          aplicarEstadoCongregado(estado);
          return estado;
        }
      } catch (e) {}
    }

    // Fallback sem CORS para file:// usando dados_congregados_cedom.js via <script>
    const baseJs = await carregarScriptCongregadoLocal();
    const mesclado = mesclarLocalComBase(baseJs, payload);
    aplicarEstadoCongregado(mesclado);
    return mesclado;
  }

  // Lista de uma turma como o SIGE mostra: quem está nela e, no fim, quem foi remanejado
  // dela para outra turma (linha REMANEJADO). O cadastro tem um registro por aluno, na turma
  // atual, com a turma de origem em remanejado_de; diários e relatórios só herdam isso.
  window.cedomAlunosDaTurma = function (alunos, turma) {
    const todos = Array.isArray(alunos) ? alunos : [];
    const saiu = todos
      .filter(a => a.remanejado_de === turma && a.turma !== turma)
      .map(a => Object.assign({}, a, { turma, situacao: "Remanejado", remanejado_para: a.turma, atendimento_aee: false }));
    return todos.filter(a => a.turma === turma).concat(saiu);
  };

  window.CedomSync = {
    ultimoEstado: null,
    sincronizarAgora: async function () {
      const local = coletarEstadoLocal();
      const payload = Object.assign({
        modo: "merge",
        origem: (window.location.origin && window.location.origin !== "null" ? window.location.origin : "file://")
      }, local);
      const estado = await requisitarSync(payload);
      if (estado) this.ultimoEstado = estado;
      return estado;
    },
    salvarNoServidor: async function (parcial) {
      const payload = Object.assign({
        modo: "save",
        origem: (window.location.origin && window.location.origin !== "null" ? window.location.origin : "file://")
      }, parcial);
      const estado = await requisitarSync(payload);
      if (estado) this.ultimoEstado = estado;
      return estado;
    },
    importarObjetoExterno: async function (obj) {
      if (!obj) return null;
      const payload = {
        modo: "merge",
        origem: "Importacao Manual JSON"
      };
      if (Array.isArray(obj)) {
        // Backup exportado direto do TRE (array de registros)
        payload.tre_registros = obj;
      } else if (typeof obj === "object") {
        if (Array.isArray(obj.tre_registros)) payload.tre_registros = obj.tre_registros;
        if (Array.isArray(obj.dados)) payload.tre_registros = obj.dados;
        if (obj.tre_cfg || obj.cfg) payload.tre_cfg = obj.tre_cfg || obj.cfg;
        if (Array.isArray(obj.folha_ponto_dias_especiais)) payload.folha_ponto_dias_especiais = obj.folha_ponto_dias_especiais;
        if (obj.chromebooks_overrides) payload.chromebooks_overrides = obj.chromebooks_overrides;
        if (obj.cardapio_placar || Array.isArray(obj.days)) payload.cardapio_placar = obj.cardapio_placar || obj;
      }
      const estado = await requisitarSync(payload);
      if (estado) this.ultimoEstado = estado;
      return estado;
    },
    baixarBackup: async function () {
      const estado = (await this.sincronizarAgora()) || this.ultimoEstado || coletarEstadoLocal();
      const agora = new Date();
      const pad = (n) => String(n).padStart(2, "0");
      const carimbo = `${agora.getFullYear()}-${pad(agora.getMonth() + 1)}-${pad(agora.getDate())}_${pad(agora.getHours())}-${pad(agora.getMinutes())}`;
      const blob = new Blob([JSON.stringify(estado, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `backup_cedom_${carimbo}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      return estado;
    }
  };

  // Dispara captura e sincronização automática ao abrir qualquer página
  window.CedomSync.sincronizarAgora();

  // ==========================================================================
  // 5. EXPIRAÇÃO POR INATIVIDADE
  // O servidor encerra a sessão depois de 15 min sem uso. Aqui a barra mostra quanto
  // falta, avisa 2 min antes e volta para o login quando acaba. Clicar ou digitar
  // conta como uso (renova no servidor no máximo 1 vez por minuto), para ninguém
  // perder um formulário no meio. Páginas dentro do portal avisam a janela principal.
  // ==========================================================================
  const AVISO_SEG = 120;
  const RENOVA_SEG = 60;

  function iniciarTempoDeSessao() {
    if (window.top !== window.self) {
      // dentro do iframe do portal: só repassa a atividade para a janela principal
      const avisar = () => { try { window.top.CedomAtividade && window.top.CedomAtividade(); } catch (e) {} };
      ["pointerdown", "keydown", "wheel", "touchstart", "input"].forEach((ev) =>
        document.addEventListener(ev, avisar, { passive: true, capture: true }));
      return;
    }
    let expiraEm = null;          // ms (relógio local)
    let ultimaRenovacao = Date.now();
    let renovando = false;
    let aviso = null;

    function aplicar(r) {
      if (r && typeof r.restante === "number") expiraEm = Date.now() + r.restante * 1000;
      desenhar();
    }

    async function consultar() {
      try {
        const r = await fetch("/api/auth/tempo", { credentials: "same-origin", cache: "no-store" });
        if (r.status === 401) return expirou();
        if (r.ok) aplicar(await r.json());
      } catch (e) {}
    }

    async function renovar() {
      if (renovando) return;
      renovando = true;
      try {
        const r = await fetch("/api/auth/renovar", {
          method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: "{}"
        });
        if (r.status === 401) return expirou();
        if (r.ok) { ultimaRenovacao = Date.now(); aplicar(await r.json()); }
      } catch (e) {
      } finally {
        renovando = false;
      }
    }

    window.CedomAtividade = function () {
      if (aviso) return;  // com o aviso aberto, só o botão "Continuar" renova
      if (Date.now() - ultimaRenovacao > RENOVA_SEG * 1000) renovar();
    };
    ["pointerdown", "keydown", "wheel", "touchstart", "input"].forEach((ev) =>
      document.addEventListener(ev, window.CedomAtividade, { passive: true, capture: true }));

    async function expirou() {
      expiraEm = 0;
      fecharAviso();
      const volta = window.location.pathname + window.location.search + window.location.hash;
      window.location.href = "/login.html?expirou=1&volta=" + encodeURIComponent(volta);
    }

    const mmss = (seg) => Math.floor(seg / 60) + ":" + String(seg % 60).padStart(2, "0");

    function abrirAviso() {
      aviso = document.createElement("div");
      aviso.id = "cedom-aviso-sessao";
      aviso.setAttribute("role", "alertdialog");
      aviso.setAttribute("aria-live", "assertive");
      aviso.innerHTML = `
        <div class="cas-caixa">
          <strong>Sua sessão vai expirar por inatividade</strong>
          <p>Por segurança, o sistema sai sozinho em <b id="cas-conta">2:00</b>.</p>
          <div class="cas-botoes">
            <button type="button" id="cas-sair">Sair agora</button>
            <button type="button" id="cas-continuar">Continuar conectado</button>
          </div>
        </div>`;
      const css = document.createElement("style");
      css.id = "cedom-aviso-sessao-css";
      css.textContent = `
        #cedom-aviso-sessao { position: fixed; inset: 0; z-index: 2147483000; background: rgba(28,25,23,.5);
          display: flex; align-items: center; justify-content: center; padding: 16px;
          font-family: "Segoe UI", system-ui, Calibri, Arial, sans-serif; }
        #cedom-aviso-sessao .cas-caixa { background: #fff; color: #1c1917; border-radius: 10px; padding: 20px;
          max-width: 380px; width: 100%; box-shadow: 0 12px 32px rgba(0,0,0,.2); }
        #cedom-aviso-sessao strong { display: block; font-size: 16px; margin-bottom: 8px; }
        #cedom-aviso-sessao p { font-size: 14px; color: #44403c; margin: 0 0 16px; }
        #cedom-aviso-sessao .cas-botoes { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
        #cedom-aviso-sessao button { min-height: 44px; padding: 0 14px; border-radius: 6px; font: inherit; font-size: 14px;
          font-weight: 600; cursor: pointer; border: 1px solid #e7e5e4; background: #fff; color: #1c1917; }
        #cedom-aviso-sessao #cas-continuar { background: #15803d; border-color: #15803d; color: #fff; }
        @media print { #cedom-aviso-sessao { display: none !important; } }`;
      document.head.appendChild(css);
      document.body.appendChild(aviso);
      aviso.querySelector("#cas-continuar").addEventListener("click", () => { fecharAviso(); renovar(); });
      aviso.querySelector("#cas-sair").addEventListener("click", () => window.bloquearSessaoCedom());
      aviso.querySelector("#cas-continuar").focus();
    }

    function fecharAviso() {
      if (aviso) aviso.remove();
      aviso = null;
    }

    function desenhar() {
      if (expiraEm === null || expiraEm === 0) return;
      const seg = Math.max(0, Math.round((expiraEm - Date.now()) / 1000));
      const pill = document.getElementById("cgn-tempo");
      if (pill) {
        pill.textContent = seg >= 60 ? `Sessão: ${Math.ceil(seg / 60)} min` : `Sessão: ${seg} s`;
        pill.classList.toggle("cgn-pill-aviso", seg <= AVISO_SEG);
        pill.title = "Tempo até a sessão expirar por inatividade (15 min sem uso)";
      }
      if (seg <= AVISO_SEG && !aviso) abrirAviso();
      if (aviso) {
        const conta = aviso.querySelector("#cas-conta");
        if (conta) conta.textContent = mmss(seg);
      }
      if (seg === 0) consultar();  // outra aba pode ter renovado; se não, o servidor responde 401
    }

    consultar();
    setInterval(desenhar, 1000);
    setInterval(consultar, 60 * 1000);  // acompanha o uso feito em outras abas
  }

  if (NO_SERVIDOR && !/\/login\.html$/.test(window.location.pathname)) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciarTempoDeSessao);
    else iniciarTempoDeSessao();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", injetarBarraGlobal);
  } else {
    injetarBarraGlobal();
  }
})();
