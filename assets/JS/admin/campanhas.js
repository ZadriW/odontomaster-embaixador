// Seção Campanhas do admin. Usa showToast, normalizarBusca, paginar e renderizarPaginacao de admin.js.
(function () {
    const dados = JSON.parse(document.getElementById('dadosCampanhas').textContent);
    let campanhas = dados.campanhas;
    const embaixadores = dados.embaixadores;
    let aba = 'ativa';
    let busca = '';
    let pagina = 1;
    let atual = null;          // campanha aberta na janela de participantes
    let inscricoes = [];
    let abaInscricoes = 'pendente';

    const SITUACAO = { ativa: 'Ativa', pendente: 'Pendente', encerrada: 'Encerrada' };
    const VAZIO = {
        ativa: 'Nenhuma campanha ativa agora.',
        pendente: 'Nenhuma campanha programada para começar.',
        encerrada: 'Nenhuma campanha encerrada ainda.',
        todas: 'Nenhuma campanha criada ainda. Clique em "Nova Campanha".',
    };
    const ICONE = {
        pessoas: 'M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z',
        editar: 'M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z',
        excluir: 'M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16',
        aprovar: 'M5 13l4 4L19 7',
        recusar: 'M6 18L18 6M6 6l12 12',
        baixar: 'M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4',
    };
    const svg = (d) => `<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="${d}"/></svg>`;
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const dataBR = (iso) => iso.split('-').reverse().join('/');  // sem new Date(): evita voltar um dia pelo fuso
    const $ = (id) => document.getElementById(id);

    // ---------- API ----------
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
        if (resposta.status === 401 || resposta.status === 403 || resposta.redirected) {
            window.location.href = '/admin/login';
            return { ok: false, data: {} };
        }
        const data = await resposta.json().catch(() => ({}));
        return { ok: resposta.ok && data.success !== false, data };
    }

    async function recarregarCampanhas() {
        const r = await api('GET', '/admin/api/campanhas');
        if (r.ok) campanhas = r.data;
        renderizar();
        if (atual) atual = campanhas.find((c) => c.id === atual.id) || atual;
    }

    // ---------- Janelas ----------
    let focoAnterior = null;
    function abrir(id) {
        focoAnterior = document.activeElement;
        const modal = $(id);
        modal.classList.add('show');
        const primeiro = modal.querySelector('input:not([type=hidden]), select, textarea, button:not(.modal-close)');
        if (primeiro) setTimeout(() => primeiro.focus(), 50);
    }
    function fechar(id) {
        $(id).classList.remove('show');
        if (id === 'participantesModal') atual = null;
        if (focoAnterior && document.contains(focoAnterior)) focoAnterior.focus();
    }
    document.querySelectorAll('[data-fechar]').forEach((b) =>
        b.addEventListener('click', () => fechar(b.closest('.modal').id)));
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        const aberta = [...document.querySelectorAll('.modal.show')].pop();
        if (aberta) fechar(aberta.id);
    });
    // Clicar fora fecha, menos no formulário (perderia o que foi digitado)
    ['excluirCampanhaModal', 'participantesModal'].forEach((id) =>
        $(id).addEventListener('click', (e) => { if (e.target.id === id) fechar(id); }));

    // ---------- Tabela ----------
    function filtradas() {
        const termo = normalizarBusca(busca).trim();
        return campanhas.filter((c) =>
            (aba === 'todas' || c.situacao === aba) &&
            (!termo || normalizarBusca([c.titulo, c.resumo, c.premio, c.tarefa].join(' ')).includes(termo)));
    }

    function linha(c) {
        const aguardando = c.pendentes
            ? `<span class="aguardando-badge">${c.pendentes} aguardando</span>` : '';
        return `<tr data-campanha-id="${c.id}">
            <td><div class="user-details">
                <span class="user-name">${esc(c.titulo)}</span>
                <span class="user-cpf">${esc(c.resumo)}</span>
            </div></td>
            <td class="periodo">${dataBR(c.inicio)}<br>até ${dataBR(c.fim)}</td>
            <td><span class="coupon-badge premio-badge">${esc(c.premio)}</span></td>
            <td><div class="participantes-cell">
                <span class="lists-value">${c.aprovados}${c.vagas ? ` / ${c.vagas}` : ''}</span>${aguardando}
            </div></td>
            <td><span class="situacao-badge situacao--${c.situacao}">${SITUACAO[c.situacao]}</span></td>
            <td><div class="action-buttons">
                <button type="button" class="action-btn add-list" data-acao="participantes" title="Participantes" aria-label="Participantes de ${esc(c.titulo)}">${svg(ICONE.pessoas)}</button>
                <button type="button" class="action-btn edit" data-acao="editar" title="Editar" aria-label="Editar ${esc(c.titulo)}">${svg(ICONE.editar)}</button>
                <button type="button" class="action-btn delete" data-acao="excluir" title="Excluir" aria-label="Excluir ${esc(c.titulo)}">${svg(ICONE.excluir)}</button>
            </div></td>
        </tr>`;
    }

    function renderizar() {
        const conta = { ativa: 0, pendente: 0, encerrada: 0, todas: campanhas.length };
        let aguardando = 0;
        campanhas.forEach((c) => { conta[c.situacao]++; aguardando += c.pendentes; });
        $('totalAtivas').textContent = conta.ativa;
        $('totalPendentes').textContent = conta.pendente;
        $('totalEncerradas').textContent = conta.encerrada;
        $('totalAguardando').textContent = aguardando;
        document.querySelectorAll('.aba[data-aba]').forEach((b) => {
            b.setAttribute('aria-pressed', String(b.dataset.aba === aba));
            b.classList.toggle('is-active', b.dataset.aba === aba);
            b.querySelector('.aba-total').textContent = conta[b.dataset.aba];
        });

        const lista = filtradas();
        const pag = paginar(lista, pagina);
        pagina = pag.pagina;
        $('campanhasCorpo').innerHTML = pag.itens.map(linha).join('');
        renderizarPaginacao($('paginacaoCampanhas'), pag, (nova) => { pagina = nova; renderizar(); });
        $('campanhasVazio').hidden = lista.length > 0;
        $('campanhasVazio').querySelector('p').textContent = busca.trim() ? 'Nenhuma campanha encontrada para a busca.' : VAZIO[aba];
    }

    document.querySelectorAll('.aba[data-aba]').forEach((b) =>
        b.addEventListener('click', () => { aba = b.dataset.aba; pagina = 1; renderizar(); }));
    $('buscaCampanha').addEventListener('input', (e) => { busca = e.target.value; pagina = 1; renderizar(); });

    $('campanhasCorpo').addEventListener('click', (e) => {
        const tr = e.target.closest('tr[data-campanha-id]');
        if (!tr) return;
        const c = campanhas.find((x) => x.id === Number(tr.dataset.campanhaId));
        const acao = e.target.closest('[data-acao]')?.dataset.acao || 'participantes';
        if (acao === 'editar') abrirFormulario(c);
        else if (acao === 'excluir') abrirExclusao(c);
        else abrirParticipantes(c);
    });

    // ---------- Criar / editar ----------
    const form = $('campanhaForm');
    const erroForm = form.querySelector('.form-erro');

    function hojeISO() {
        const d = new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    }

    function abrirFormulario(c) {
        form.reset();
        erroForm.hidden = true;
        $('campanhaModalTitulo').textContent = c ? 'Editar Campanha' : 'Nova Campanha';
        form.querySelector('[type=submit] span').textContent = c ? 'Salvar Alterações' : 'Criar Campanha';
        form.elements.id.value = c ? c.id : '';
        if (c) {
            ['titulo', 'resumo', 'premio', 'tarefa', 'descricao', 'inicio', 'fim'].forEach((k) => { form.elements[k].value = c[k]; });
            form.elements.vagas.value = c.vagas ?? '';
            form.elements.rede.value = c.rede || '';
        } else {
            form.elements.inicio.value = hojeISO();
        }
        form.elements.fim.min = form.elements.inicio.value;
        abrir('campanhaModal');
    }
    form.elements.inicio.addEventListener('change', () => { form.elements.fim.min = form.elements.inicio.value; });
    $('novaCampanhaBtn').addEventListener('click', () => abrirFormulario(null));

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const corpo = Object.fromEntries(new FormData(form));
        const id = corpo.id;
        delete corpo.id;
        const botao = form.querySelector('[type=submit]');
        botao.disabled = true;
        const r = await api(id ? 'PUT' : 'POST', id ? `/admin/api/campanhas/${id}` : '/admin/api/campanhas', corpo);
        botao.disabled = false;
        if (!r.ok) {
            erroForm.textContent = r.data.message || 'Não foi possível salvar.';
            erroForm.hidden = false;
            return;
        }
        fechar('campanhaModal');
        showToast(r.data.message, 'success');
        if (r.data.campanha && aba !== 'todas') aba = r.data.campanha.situacao;  // mostra a aba onde ela foi parar
        await recarregarCampanhas();
        if (r.data.campanha) irPara(r.data.campanha.id);
    });

    // ---------- Excluir ----------
    let paraExcluir = null;
    function abrirExclusao(c) {
        paraExcluir = c;
        $('excluirCampanhaNome').textContent = c.titulo;
        const inscritos = c.aprovados + c.pendentes + c.recusados;
        $('excluirCampanhaAviso').textContent = inscritos
            ? `As ${inscritos} inscrições dela também serão apagadas. Esta ação não pode ser desfeita.`
            : 'Esta ação não pode ser desfeita.';
        abrir('excluirCampanhaModal');
    }
    $('excluirCampanhaConfirmar').addEventListener('click', async (e) => {
        e.currentTarget.disabled = true;
        const r = await api('DELETE', `/admin/api/campanhas/${paraExcluir.id}`);
        e.currentTarget.disabled = false;
        if (!r.ok) return showToast(r.data.message || 'Erro ao excluir.', 'error');
        fechar('excluirCampanhaModal');
        showToast(r.data.message, 'success');
        await recarregarCampanhas();
    });

    // ---------- Participantes ----------
    const STATUS = { pendente: 'Aguardando', aprovado: 'Aprovado', recusado: 'Recusado' };
    const ACOES = {  // o que cada situação permite fazer
        pendente: [['aprovado', 'Aprovar', 'aprovar'], ['recusado', 'Recusar', 'recusar']],
        aprovado: [['recusado', 'Recusar', 'recusar'], ['remover', 'Remover da campanha', 'excluir']],
        recusado: [['aprovado', 'Aprovar', 'aprovar'], ['remover', 'Remover da campanha', 'excluir']],
    };
    const VAZIO_INSCRICOES = {
        pendente: 'Nenhuma inscrição aguardando análise.',
        aprovado: 'Ninguém aprovado ainda.',
        recusado: 'Nenhuma inscrição recusada.',
    };

    async function abrirParticipantes(c) {
        atual = c;
        $('participantesTitulo').textContent = c.titulo;
        $('participantesSubtitulo').textContent = `${SITUACAO[c.situacao]} · ${dataBR(c.inicio)} até ${dataBR(c.fim)}`;
        abaInscricoes = c.pendentes ? 'pendente' : 'aprovado';
        inscricoes = [];
        $('participantesLista').innerHTML = '<li class="participantes-vazio">Carregando...</li>';
        abrir('participantesModal');
        await carregarInscricoes();
    }

    async function carregarInscricoes() {
        const r = await api('GET', `/admin/api/campanhas/${atual.id}/inscricoes`);
        if (!r.ok) return showToast(r.data.message || 'Erro ao carregar inscrições.', 'error');
        inscricoes = r.data;
        renderizarInscricoes();
    }

    function renderizarInscricoes() {
        const conta = { pendente: 0, aprovado: 0, recusado: 0 };
        inscricoes.forEach((i) => { conta[i.status]++; });
        document.querySelectorAll('.aba[data-status]').forEach((b) => {
            b.setAttribute('aria-pressed', String(b.dataset.status === abaInscricoes));
            b.classList.toggle('is-active', b.dataset.status === abaInscricoes);
            b.querySelector('.aba-total').textContent = conta[b.dataset.status];
        });

        const visiveis = inscricoes.filter((i) => i.status === abaInscricoes);
        $('participantesLista').innerHTML = visiveis.length ? visiveis.map((i) => `
            <li class="participante" data-inscricao-id="${i.id}">
                ${avatarEmbaixador(i.nome, fotoEmbaixador({ id: i.user_id, foto: i.foto }))}
                <div class="user-details">
                    <span class="user-name">${esc(i.nome)}</span>
                    <span class="user-cpf">${esc(i.cpf)} · ${esc(i.cupom)}</span>
                    ${i.status === 'aprovado' ? (i.video
                        ? `<span class="video-status video-status--ok">Vídeo enviado em ${dataBR(i.video_enviado_em.slice(0, 10))}</span>`
                        : '<span class="video-status">Ainda não enviou o vídeo</span>') : ''}
                </div>
                <span class="situacao-badge inscricao--${i.status}">${STATUS[i.status]}</span>
                <div class="action-buttons">${i.video ? `
                    <a class="action-btn video" href="/admin/inscricoes/${i.id}/video" download
                       title="Baixar vídeo" aria-label="Baixar vídeo de ${esc(i.nome)}">${svg(ICONE.baixar)}</a>` : ''}${ACOES[i.status].map(([acao, rotulo, icone]) => `
                    <button type="button" class="action-btn ${icone === 'aprovar' ? 'add-list' : icone === 'recusar' ? 'edit' : 'delete'}"
                            data-acao="${acao}" title="${rotulo}" aria-label="${rotulo}: ${esc(i.nome)}">${svg(ICONE[icone])}</button>`).join('')}
                </div>
            </li>`).join('') : `<li class="participantes-vazio">${VAZIO_INSCRICOES[abaInscricoes]}</li>`;

        // No seletor, só quem ainda não está aprovado nesta campanha
        const aprovados = new Set(inscricoes.filter((i) => i.status === 'aprovado').map((i) => i.user_id));
        const livres = embaixadores.filter((u) => !aprovados.has(u.id));
        $('adicionarParticipante').innerHTML = `<option value="">${livres.length ? 'Escolha um embaixador' : 'Todos os embaixadores já participam'}</option>` +
            livres.map((u) => `<option value="${u.id}">${esc(u.name)} · ${esc(u.cpf)}</option>`).join('');
    }

    document.querySelectorAll('.aba[data-status]').forEach((b) =>
        b.addEventListener('click', () => { abaInscricoes = b.dataset.status; renderizarInscricoes(); }));

    $('participantesLista').addEventListener('click', async (e) => {
        const botao = e.target.closest('[data-acao]');
        if (!botao) return;
        const id = botao.closest('[data-inscricao-id]').dataset.inscricaoId;
        const inscricao = inscricoes.find((i) => String(i.id) === id);
        if (botao.dataset.acao === 'remover' && inscricao?.video &&
            !window.confirm(`Remover ${inscricao.nome} apaga também o vídeo enviado. Continuar?`)) return;
        botao.disabled = true;
        const r = botao.dataset.acao === 'remover'
            ? await api('DELETE', `/admin/api/inscricoes/${id}`)
            : await api('PUT', `/admin/api/inscricoes/${id}`, { status: botao.dataset.acao });
        if (!r.ok) {
            botao.disabled = false;
            return showToast(r.data.message || 'Não foi possível atualizar.', 'error');
        }
        showToast(r.data.message, 'success');
        await Promise.all([carregarInscricoes(), recarregarCampanhas()]);
    });

    $('adicionarParticipanteForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        const userId = $('adicionarParticipante').value;
        if (!userId) return $('adicionarParticipante').focus();
        const r = await api('POST', `/admin/api/campanhas/${atual.id}/inscricoes`, { user_id: Number(userId) });
        if (!r.ok) return showToast(r.data.message || 'Não foi possível adicionar.', 'error');
        showToast(r.data.message, 'success');
        abaInscricoes = 'aprovado';
        await Promise.all([carregarInscricoes(), recarregarCampanhas()]);
    });

    // Vindo da busca de outra página: ?q= filtra a tabela, ?abrir= abre os participantes
    /** Mostra a página em que a campanha está (na aba atual, ou na dela se não estiver na atual) */
    function irPara(id) {
        const c = campanhas.find((x) => x.id === Number(id));
        if (!c) return null;
        if (!filtradas().includes(c)) {
            aba = c.situacao;
            busca = $('buscaCampanha').value = '';
        }
        pagina = Math.floor(filtradas().indexOf(c) / ITENS_POR_PAGINA) + 1;
        renderizar();
        return c;
    }

    function abrirPorId(id) {
        const c = irPara(id);
        if (!c) return showToast('Campanha não encontrada.', 'error');
        abrirParticipantes(c);
    }
    window.abrirCampanhaAdmin = abrirPorId;  // a busca do cabeçalho usa quando o resultado é desta página

    const params = new URLSearchParams(location.search);
    if (params.has('q')) {
        busca = $('buscaCampanha').value = params.get('q');
        aba = 'todas';
    }
    renderizar();
    if (params.has('abrir')) abrirPorId(params.get('abrir'));
    if (params.has('q') || params.has('abrir')) history.replaceState(null, '', location.pathname);
})();
