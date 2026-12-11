// Busca do cabeçalho do admin (pages/admin/_busca.html): painel com embaixadores e campanhas.
// O mesmo input continua filtrando a tabela da página; isso fica no JS de cada página.
(function () {
    const input = document.querySelector('[data-busca-global]');
    if (!input) return;
    const caixa = input.closest('.busca-global');
    const painel = document.getElementById('buscaResultados');
    const pagina = location.pathname.startsWith('/admin/campanhas') ? 'campanhas'
        : location.pathname === '/admin/embaixadores' ? 'embaixadores' : 'outra';
    const SITUACAO = { ativa: 'Ativa', pendente: 'Pendente', encerrada: 'Encerrada' };
    let espera;
    let ultima = 0;  // descarta respostas que chegam fora de ordem

    function mostrar(sim) {
        painel.hidden = !sim;
        input.setAttribute('aria-expanded', String(sim));
    }

    function verTodos(href, rotulo, propria) {
        // Na própria página a tabela abaixo já está filtrada pelo mesmo texto: só leva até ela
        return `<a class="busca-ver-todos" href="${href}"${propria ? ' data-tabela' : ''}>${rotulo}</a>`;
    }

    function renderizar(q, data) {
        const termo = encodeURIComponent(q);
        let html = '';
        if (data.total_embaixadores) {
            html += `<section class="busca-grupo" aria-label="Embaixadores">
                <h3>Embaixadores <span>${data.total_embaixadores}</span></h3>
                ${data.embaixadores.map((u) => `
                    <a class="busca-item" href="/admin/embaixadores/${u.id}">
                        <span class="busca-avatar" aria-hidden="true">${escapeHtml((u.name || '?').trim().charAt(0).toUpperCase())}</span>
                        <span class="busca-texto">
                            <span class="busca-titulo">${escapeHtml(u.name)}</span>
                            <span class="busca-sub">${escapeHtml(u.cpf)} · ${escapeHtml(u.coupon)}</span>
                        </span>
                    </a>`).join('')}
                ${data.total_embaixadores > data.embaixadores.length
                    ? verTodos(`/admin/embaixadores?q=${termo}`, `Ver os ${data.total_embaixadores} embaixadores`, pagina === 'embaixadores') : ''}
            </section>`;
        }
        if (data.total_campanhas) {
            html += `<section class="busca-grupo" aria-label="Campanhas">
                <h3>Campanhas <span>${data.total_campanhas}</span></h3>
                ${data.campanhas.map((c) => `
                    <a class="busca-item" href="/admin/campanhas?abrir=${c.id}" data-campanha="${c.id}">
                        <span class="busca-texto">
                            <span class="busca-titulo">${escapeHtml(c.titulo)}</span>
                            <span class="busca-sub">${escapeHtml(c.resumo)}</span>
                        </span>
                        <span class="situacao-badge situacao--${c.situacao}">${SITUACAO[c.situacao]}</span>
                    </a>`).join('')}
                ${data.total_campanhas > data.campanhas.length
                    ? verTodos(`/admin/campanhas?q=${termo}`, `Ver as ${data.total_campanhas} campanhas`, pagina === 'campanhas') : ''}
            </section>`;
        }
        painel.innerHTML = html || `<p class="busca-vazio">Nada encontrado para “${escapeHtml(q)}”.</p>`;
    }

    async function buscar() {
        const q = input.value.trim();
        if (q.length < 2) {
            painel.innerHTML = '';
            return mostrar(false);
        }
        const minha = ++ultima;
        let resposta;
        try {
            resposta = await fetch(`/admin/api/busca?q=${encodeURIComponent(q)}`, { credentials: 'same-origin' });
        } catch {
            return;  // sem conexão: a tabela da página continua filtrando
        }
        if (resposta.status === 401 || resposta.status === 403 || resposta.redirected) {
            window.location.href = '/admin/login';
            return;
        }
        const data = await resposta.json().catch(() => null);
        if (!data || minha !== ultima) return;
        renderizar(q, data);
        mostrar(true);
    }

    input.addEventListener('input', () => {
        clearTimeout(espera);
        espera = setTimeout(buscar, 200);
    });
    input.addEventListener('focus', () => {
        if (painel.innerHTML && input.value.trim().length >= 2) mostrar(true);
    });

    // Teclado: ↓ entra no painel, ↑/↓ percorre, Esc fecha e volta para o campo
    caixa.addEventListener('keydown', (e) => {
        const itens = [...painel.querySelectorAll('a')];
        const i = itens.indexOf(document.activeElement);
        if (e.key === 'Escape' && !painel.hidden) {
            e.stopPropagation();
            mostrar(false);
            input.focus();
        } else if (e.key === 'ArrowDown' && itens.length && !painel.hidden) {
            e.preventDefault();
            itens[Math.min(i + 1, itens.length - 1)].focus();
        } else if (e.key === 'ArrowUp' && i >= 0) {
            e.preventDefault();
            (i === 0 ? input : itens[i - 1]).focus();
        }
    });
    document.addEventListener('click', (e) => {
        if (!caixa.contains(e.target)) mostrar(false);
    });

    // Resultado desta mesma página abre direto, sem recarregar
    painel.addEventListener('click', (e) => {
        const link = e.target.closest('a');
        if (!link) return;
        if (link.hasAttribute('data-tabela')) {
            e.preventDefault();
            mostrar(false);
            document.querySelector('.table-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        } else if (link.dataset.campanha && pagina === 'campanhas' && window.abrirCampanhaAdmin) {
            e.preventDefault();
            mostrar(false);
            window.abrirCampanhaAdmin(link.dataset.campanha);
        }
    });
})();
