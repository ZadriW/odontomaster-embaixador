// Seção Embaixadores do admin: a lista (embaixadores.html) e a ficha (embaixador.html).
// Usa showToast, normalizarBusca, paginar, renderizarPaginacao e ITENS_POR_PAGINA de admin.js.
(function () {
    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const AVISO = 'avisoAdmin';  // mensagem que sobrevive ao redirecionamento depois de liberar/recusar

    async function api(metodo, url, corpo) {
        const opcoes = { method: metodo, credentials: 'same-origin', headers: {} };
        if (corpo !== undefined) {
            opcoes.headers['Content-Type'] = 'application/json';
            opcoes.body = JSON.stringify(corpo);
        }
        let resposta;
        try {
            resposta = await fetch(url, opcoes);
        } catch {
            return { ok: false, data: { message: 'Sem conexão. Tente de novo.' } };
        }
        if (resposta.status === 401 || resposta.redirected) {
            window.location.href = '/admin/login';
            return { ok: false, data: {} };
        }
        const data = await resposta.json().catch(() => ({}));
        return { ok: resposta.ok && data.success !== false, data };
    }

    // ---------- Janelas (mesmo comportamento das de Campanhas) ----------
    let focoAnterior = null;
    function abrir(id) {
        focoAnterior = document.activeElement;
        const modal = $(id);
        modal.classList.add('show');
        const primeiro = modal.querySelector('input:not([type=hidden]), select, textarea, .btn-secondary');
        if (primeiro) setTimeout(() => primeiro.focus(), 50);
    }
    function fechar(id) {
        $(id).classList.remove('show');
        if (focoAnterior && document.contains(focoAnterior)) focoAnterior.focus();
    }
    document.querySelectorAll('[data-fechar]').forEach((b) =>
        b.addEventListener('click', () => fechar(b.closest('.modal').id)));
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        const aberta = [...document.querySelectorAll('.modal.show')].pop();
        if (aberta) fechar(aberta.id);
    });

    const aviso = sessionStorage.getItem(AVISO);
    if (aviso) {
        sessionStorage.removeItem(AVISO);
        showToast(aviso, 'success');
    }

    if ($('dadosEmbaixadores')) lista();
    if ($('ficha')) ficha();

    // ================= Lista =================
    function lista() {
        const dados = JSON.parse($('dadosEmbaixadores').textContent);
        const params = new URLSearchParams(location.search);
        // A aba Recadastro só existe depois que o admin abriu um período (embaixadores.html)
        const abas = [...document.querySelectorAll('.aba[data-aba]')].map((b) => b.dataset.aba);
        let aba = abas.includes(params.get('aba')) ? params.get('aba') : 'embaixadores';
        let busca = '';
        let pagina = 1;

        const COLUNAS = {
            embaixadores: ['Embaixador', 'Contato', 'Faculdade', 'Cupom', 'Campanhas'],
            pedidos: ['Pessoa', 'Contato', 'Faculdade', 'Enviado em'],
            alteracoes: ['Embaixador', 'Campos alterados', 'Enviado em'],
            recadastro: ['Embaixador', 'Situação', 'Respondido em', 'Dados alterados'],
        };
        const SELO = { confirmou: 'situacao--ativa', sem_resposta: 'situacao--pendente',
                       desativou: 'inscricao--recusado', inativo: 'inscricao--recusado' };
        const VAZIO = {
            embaixadores: 'Nenhum embaixador cadastrado ainda.',
            pedidos: 'Nenhum pedido aguardando liberação.',
            alteracoes: 'Nenhuma alteração de dados aguardando aprovação.',
            recadastro: 'Nenhum embaixador cadastrado ainda.',
        };
        const nada = '<span class="ficha-vazio">—</span>';

        function avatar(p, tipo) {  // pedido usa a foto do pedido; embaixador e alteração, a do embaixador
            return avatarEmbaixador(p.nome, p.foto ? `/admin/${tipo}/${p.id}/foto` : null);
        }
        const contato = (p) => (p.email || p.telefone)
            ? `<div class="user-details"><span>${esc(p.email || '')}</span><span class="user-cpf">${esc(p.telefone || '')}</span></div>`
            : nada;

        function linha(p) {
            const tipo = aba === 'pedidos' ? 'pedidos' : 'embaixadores';
            const id = aba === 'alteracoes' ? p.user_id : p.id;  // a alteração abre a ficha do embaixador
            const href = `/admin/${tipo}/${id}`;
            const pessoa = `<div class="user-info">${avatar({ ...p, id }, tipo)}<div class="user-details">
                <a class="user-name" href="${href}">${esc(p.nome)}</a>
                <span class="user-cpf">${esc(p.cpf)}${p.ativo === false ? ' <span class="situacao-badge inscricao--recusado">Inativo</span>' : ''}</span></div></div>`;
            if (aba === 'recadastro') {
                return `<tr data-href="${href}"><td>${pessoa}</td>
                    <td><span class="situacao-badge ${SELO[p.situacao]}">${esc(p.situacao_rotulo)}</span></td>
                    <td class="periodo">${p.respondido_em ? esc(p.respondido_em) : nada}</td>
                    <td>${p.campos ? esc(p.campos) : nada}</td></tr>`;
            }
            if (aba === 'alteracoes') {
                return `<tr data-href="${href}"><td>${pessoa}</td><td>${esc(p.campos)}</td>
                    <td class="periodo">${esc(p.enviado_em)}</td></tr>`;
            }
            if (aba === 'pedidos') {
                return `<tr data-href="${href}"><td>${pessoa}</td><td>${contato(p)}</td>
                    <td>${p.faculdade ? esc(p.faculdade) : nada}${p.semestre ? ` · ${p.semestre}º sem.` : ''}</td>
                    <td class="periodo">${esc(p.enviado_em)}</td></tr>`;
            }
            return `<tr data-href="${href}"><td>${pessoa}</td><td>${contato(p)}</td>
                <td>${p.faculdade ? esc(p.faculdade) : nada}${p.semestre ? ` · ${p.semestre}º sem.` : ''}</td>
                <td><span class="coupon-badge">${esc(p.cupom)}</span></td>
                <td><span class="lists-value">${p.campanhas}</span></td></tr>`;
        }

        function filtrados() {
            const termo = normalizarBusca(busca).trim();
            const digitos = termo.replace(/\D/g, '');
            return dados[aba].filter((p) => !termo ||
                normalizarBusca([p.nome, p.cpf, p.cupom, p.email, p.telefone, p.faculdade, p.campos, p.situacao_rotulo].join(' ')).includes(termo) ||
                (digitos.length >= 3 && [p.cpf, p.telefone].join(' ').replace(/\D/g, '').includes(digitos)));
        }

        function renderizar() {
            $('totalEmbaixadores').textContent = dados.embaixadores.length;
            $('totalPedidos').textContent = dados.pedidos.length;
            $('totalComContato').textContent = dados.embaixadores.filter((u) => u.email || u.telefone).length;
            $('totalEmCampanhas').textContent = dados.embaixadores.filter((u) => u.campanhas).length;
            document.querySelectorAll('.aba[data-aba]').forEach((b) => {
                b.setAttribute('aria-pressed', String(b.dataset.aba === aba));
                b.classList.toggle('is-active', b.dataset.aba === aba);
                // Recadastro conta só quem falta responder: é o que pede ação
                b.querySelector('.aba-total').textContent = b.dataset.aba === 'recadastro'
                    ? dados.recadastro.filter((p) => p.situacao === 'sem_resposta').length : dados[b.dataset.aba].length;
            });
            $('tituloTabela').textContent = { pedidos: 'Aguardando liberação', alteracoes: 'Alterações de dados', recadastro: 'Recadastro' }[aba] || 'Embaixadores';
            $('embaixadoresCabeca').innerHTML = `<tr>${COLUNAS[aba].map((c) => `<th>${c}</th>`).join('')}</tr>`;

            const itens = filtrados();
            const pag = paginar(itens, pagina);
            pagina = pag.pagina;
            $('embaixadoresCorpo').innerHTML = pag.itens.map(linha).join('');
            renderizarPaginacao($('paginacaoEmbaixadoresSecao'), pag, (nova) => { pagina = nova; renderizar(); });
            $('embaixadoresVazio').hidden = itens.length > 0;
            $('embaixadoresVazio').querySelector('p').textContent = busca.trim() ? 'Ninguém encontrado para a busca.' : VAZIO[aba];
        }

        function irAba(nova) {
            aba = nova;
            pagina = 1;
            renderizar();
            history.replaceState(null, '', aba === 'embaixadores' ? location.pathname : `?aba=${aba}`);
        }
        document.querySelectorAll('.aba[data-aba]').forEach((b) => b.addEventListener('click', () => irAba(b.dataset.aba)));
        document.querySelector('[data-ir-aba]').addEventListener('click', () => irAba('pedidos'));
        $('buscaEmbaixador').addEventListener('input', (e) => { busca = e.target.value; pagina = 1; renderizar(); });
        // A linha inteira abre a ficha; o link do nome continua sendo o caminho pelo teclado
        $('embaixadoresCorpo').addEventListener('click', (e) => {
            const tr = e.target.closest('tr[data-href]');
            if (tr && !e.target.closest('a')) location.href = tr.dataset.href;
        });

        if (params.has('q')) {  // vindo do "Ver todos" da busca do cabeçalho
            busca = $('buscaEmbaixador').value = params.get('q');
            history.replaceState(null, '', aba === 'embaixadores' ? location.pathname : `?aba=${aba}`);
        }
        renderizar();
    }

    // ================= Ficha =================
    function ficha() {
        const id = $('ficha').dataset.id;

        // ---- Editar dados (embaixador) ----
        const editar = $('editarForm');
        if (editar) {
            const erro = editar.querySelector('.form-erro');
            $('editarBtn').addEventListener('click', () => { erro.hidden = true; abrir('editarModal'); });
            editar.addEventListener('submit', async (e) => {
                e.preventDefault();
                editar.querySelectorAll('[aria-invalid]').forEach((c) => c.removeAttribute('aria-invalid'));
                const botao = editar.querySelector('[type=submit]');
                botao.disabled = true;
                const r = await api('PUT', `/admin/api/embaixadores/${id}`, Object.fromEntries(new FormData(editar)));
                botao.disabled = false;
                if (!r.ok) {
                    erro.textContent = r.data.message || 'Não foi possível salvar.';
                    erro.hidden = false;
                    const campo = r.data.campo && editar.elements[r.data.campo];
                    if (campo) {
                        campo.setAttribute('aria-invalid', 'true');
                        campo.focus();
                    }
                    return;
                }
                sessionStorage.setItem(AVISO, r.data.message);
                location.reload();
            });
        }

        // ---- Alteração de dados pedida pelo embaixador ----
        document.querySelectorAll('[data-decidir]').forEach((botao) => botao.addEventListener('click', async () => {
            const alteracao = botao.closest('[data-alteracao]').dataset.alteracao;
            botao.disabled = true;
            const r = await api('PUT', `/admin/api/alteracoes/${alteracao}`, { decisao: botao.dataset.decidir });
            botao.disabled = false;
            if (!r.ok) return showToast(r.data.message || 'Não foi possível salvar a decisão.', 'error');
            sessionStorage.setItem(AVISO, r.data.message);
            location.reload();
        }));

        // ---- Foto do perfil: o embaixador troca pelo app sem aprovação; o admin tira a inadequada ----
        const fotoRemover = $('fotoRemover');
        if (fotoRemover) fotoRemover.addEventListener('click', async () => {
            fotoRemover.disabled = true;
            const r = await api('DELETE', `/admin/api/embaixadores/${id}/foto`);
            fotoRemover.disabled = false;
            if (!r.ok) return showToast(r.data.message || 'Não foi possível remover a foto.', 'error');
            sessionStorage.setItem(AVISO, r.data.message);
            location.reload();
        });

        // ---- Inativar / reativar (Recadastro). Inativar pede um segundo toque ----
        const ativoBtn = $('ativoBtn');
        if (ativoBtn) ativoBtn.addEventListener('click', async () => {
            const ativar = ativoBtn.dataset.ativo === 'true';
            if (!ativar && !ativoBtn.dataset.confirmar) {
                ativoBtn.dataset.confirmar = 'sim';
                ativoBtn.textContent = 'Confirmar: inativar';
                return;
            }
            ativoBtn.disabled = true;
            const r = await api('PUT', `/admin/api/embaixadores/${id}/ativo`, { ativo: ativar });
            ativoBtn.disabled = false;
            if (!r.ok) return showToast(r.data.message || 'Não foi possível alterar.', 'error');
            sessionStorage.setItem(AVISO, r.data.message);
            location.reload();
        });

        // ---- Card (arte do time que o embaixador baixa pelo menu) ----
        const cardInput = $('cardInput');
        if (cardInput) {
            const enviarCard = $('cardEnviar');
            async function card(metodo, corpo) {
                enviarCard.disabled = true;
                let r;
                try {
                    // X-Requested-With: o servidor recusa envio de formulário vindo de outro site
                    r = await fetch(`/admin/api/embaixadores/${id}/card`,
                        { method: metodo, body: corpo, credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' } });
                } catch {
                    enviarCard.disabled = false;
                    return showToast('Sem conexão. Tente de novo.', 'error');
                }
                if (r.status === 401 || r.redirected) return (location.href = '/admin/login');
                const data = await r.json().catch(() => ({}));
                enviarCard.disabled = false;
                if (!r.ok) return showToast(data.message || 'Não foi possível salvar o card.', 'error');
                sessionStorage.setItem(AVISO, data.message);
                location.reload();
            }
            enviarCard.addEventListener('click', () => cardInput.click());
            cardInput.addEventListener('change', () => {
                if (!cardInput.files.length) return;
                const corpo = new FormData();
                corpo.append('card', cardInput.files[0]);
                cardInput.value = '';
                card('POST', corpo);
            });
            if ($('cardRemover')) $('cardRemover').addEventListener('click', () => card('DELETE'));
        }

        // ---- Liberar acesso (pedido) ----
        const liberar = $('liberarForm');
        if (liberar) {
            const erro = liberar.querySelector('.form-erro');
            $('liberarBtn').addEventListener('click', () => { erro.hidden = true; abrir('liberarModal'); });
            liberar.addEventListener('submit', async (e) => {
                e.preventDefault();
                const botao = liberar.querySelector('[type=submit]');
                botao.disabled = true;
                const corpo = { ...Object.fromEntries(new FormData(liberar)), cpf: liberar.dataset.cpf };
                const r = await api('POST', '/admin/api/user', corpo);
                botao.disabled = false;
                if (!r.ok) {
                    erro.textContent = r.data.message || 'Não foi possível liberar o acesso.';
                    erro.hidden = false;
                    return;
                }
                sessionStorage.setItem(AVISO, `Acesso liberado! Login: CPF ${liberar.dataset.cpf}.`);
                location.href = `/admin/embaixadores/${r.data.user.id}`;
            });

            $('recusarBtn').addEventListener('click', () => abrir('recusarModal'));
            $('recusarModal').addEventListener('click', (e) => { if (e.target.id === 'recusarModal') fechar('recusarModal'); });
            $('recusarConfirmar').addEventListener('click', async (e) => {
                e.currentTarget.disabled = true;
                const r = await api('DELETE', `/admin/api/pedidos/${id}`);
                e.currentTarget.disabled = false;
                if (!r.ok) return showToast(r.data.message || 'Não foi possível recusar.', 'error');
                sessionStorage.setItem(AVISO, r.data.message);
                location.href = '/admin/embaixadores?aba=pedidos';
            });
        }
    }
})();
