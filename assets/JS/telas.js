// Interações das telas novas: avisos de demonstração, "Ler mais", o menu lateral e a inscrição em campanha.
(function () {
    const toast = document.getElementById('toast');
    let timer;

    function avisar(mensagem) {
        toast.textContent = mensagem;
        toast.classList.add('show');
        clearTimeout(timer);
        timer = setTimeout(() => toast.classList.remove('show'), 3000);
    }

    window.avisar = avisar; // usado também por cadastro.js

    // Menu lateral (Figma 94:191): dialog modal, então foco preso, Esc e devolução do foco já vêm do navegador.
    // Fechar espera a animação de saída; com movimento reduzido ela dura ~0 e fecha na hora.
    const menu = document.getElementById('menuLateral');
    function fecharMenu() {
        if (!menu.open || menu.classList.contains('fechando')) return;
        menu.classList.add('fechando');
        menu.addEventListener('animationend', () => {
            menu.classList.remove('fechando');
            menu.close();
        }, { once: true });
    }
    if (menu) {
        for (const botao of document.getElementsByClassName('menu-abrir')) {
            botao.addEventListener('click', () => {
                menu.querySelector('.menu-aviso').textContent = '';
                menu.showModal();
            });
        }
        menu.querySelector('.menu-fechar').addEventListener('click', fecharMenu);
        menu.addEventListener('click', (e) => { if (e.target === menu) fecharMenu(); }); // clique no fundo desfocado
        menu.addEventListener('cancel', (e) => { e.preventDefault(); fecharMenu(); });    // Esc
        // Voltar pelo navegador restaura a página da memória (bfcache): ela não pode voltar com o menu aberto
        addEventListener('pagehide', () => { if (menu.open) menu.close(); });
    }

    // Foto do perfil (círculo do menu e Dados Pessoais): vale na hora; a página recarrega com a foto nova
    const AVISO_FOTO = 'avisoFoto';
    if (sessionStorage.getItem(AVISO_FOTO)) {
        avisar(sessionStorage.getItem(AVISO_FOTO));
        sessionStorage.removeItem(AVISO_FOTO);
    }
    for (const botao of document.querySelectorAll('[data-trocar-foto]')) {
        const input = botao.nextElementSibling;
        // Dentro do menu o toast ficaria atrás do fundo do dialog: o erro aparece no próprio menu
        const erro = (mensagem) => {
            const noMenu = botao.closest('dialog')?.querySelector('.menu-aviso');
            if (noMenu) noMenu.textContent = mensagem;
            else avisar(mensagem);
        };
        botao.addEventListener('click', () => input.click());
        input.addEventListener('change', async () => {
            if (!input.files.length) return;
            const corpo = new FormData();
            corpo.append('foto', input.files[0]);
            input.value = '';
            const rotulo = botao.textContent;
            botao.disabled = true;
            botao.setAttribute('aria-busy', 'true');
            if (!botao.closest('dialog')) botao.textContent = 'Enviando foto…';
            try {
                // X-Requested-With: o servidor recusa envio de formulário vindo de outro site
                const r = await fetch('/minha-foto', { method: 'POST', body: corpo, headers: { 'X-Requested-With': 'fetch' } });
                if (r.redirected) return (location.href = r.url);  // sessão expirou: vai para o login
                const data = await r.json().catch(() => ({}));
                if (r.ok && data.success) {
                    sessionStorage.setItem(AVISO_FOTO, data.message);
                    return location.reload();
                }
                erro(data.message || 'Não foi possível enviar a foto. Tente de novo.');
            } catch {
                erro('Sem conexão. Tente de novo.');
            }
            botao.disabled = false;
            botao.removeAttribute('aria-busy');
            if (!botao.closest('dialog')) botao.textContent = rotulo;
        });
    }

    document.addEventListener('click', (e) => {
        const aviso = e.target.closest('[data-aviso]');
        // Dentro do menu o toast ficaria atrás do fundo do dialog: o aviso aparece no próprio menu
        const avisoNoMenu = aviso && aviso.closest('dialog')?.querySelector('.menu-aviso');
        if (avisoNoMenu) avisoNoMenu.textContent = aviso.dataset.aviso;
        else if (aviso) avisar(aviso.dataset.aviso);

        const lerMais = e.target.closest('.ler-mais');
        if (lerMais) {
            const texto = document.getElementById(lerMais.getAttribute('aria-controls'));
            const aberto = texto.classList.toggle('aberto');
            lerMais.setAttribute('aria-expanded', String(aberto));
            lerMais.textContent = aberto ? '−Ler menos' : '+Ler mais';
        }
    });

    // "Ler mais" só aparece quando o texto foi cortado (na coluna larga do desktop ele costuma caber inteiro)
    function ajustarLerMais() {
        for (const botao of document.getElementsByClassName('ler-mais')) {
            const texto = document.getElementById(botao.getAttribute('aria-controls'));
            if (texto && !texto.classList.contains('aberto')) botao.hidden = texto.scrollHeight <= texto.clientHeight + 1;
        }
    }
    let quadro;
    window.addEventListener('resize', () => { cancelAnimationFrame(quadro); quadro = requestAnimationFrame(ajustarLerMais); });
    document.fonts.ready.then(ajustarLerMais);
    ajustarLerMais();

    // "Quero participar!" → confirmação num dialog → pedido gravado → vira "Solicitação enviada"
    const querer = document.getElementById('queroParticipar');
    const confirmacao = document.getElementById('confirmarInscricao');
    if (querer && confirmacao) {
        const sim = confirmacao.querySelector('[data-confirmar]');
        const erro = confirmacao.querySelector('.janela-erro');
        querer.addEventListener('click', () => { erro.hidden = true; confirmacao.showModal(); });
        confirmacao.addEventListener('click', (e) => { if (e.target === confirmacao) confirmacao.close(); });
        sim.addEventListener('click', async () => {
            sim.disabled = true;
            try {
                const r = await fetch(confirmacao.dataset.url, {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
                });
                const dados = await r.json().catch(() => ({}));
                if (r.status === 401 && dados.redirect) { location.href = dados.redirect; return; }
                if (!r.ok || !dados.success) throw new Error(dados.message || 'Não foi possível enviar. Tente de novo.');
                confirmacao.close();
                const enviado = document.getElementById('modeloEnviado').content.firstElementChild;
                querer.replaceWith(enviado);
                enviado.focus(); // o foco voltaria para o botão que acabou de sumir
                avisar('Pronto! Agora é só aguardar a aprovação do time.');
            } catch (falha) {
                erro.textContent = falha instanceof TypeError ? 'Sem conexão. Tente de novo.' : falha.message;
                erro.hidden = false; // dentro da janela: o toast ficaria atrás do fundo escuro
            } finally {
                sim.disabled = false;
            }
        });
    }

    // Recadastro: "Desativar cadastro por enquanto" → confirmação → fica inativo e a tela vira "pausado"
    const desativar = document.getElementById('desativarCadastro');
    const pausar = document.getElementById('confirmarDesativar');
    if (desativar && pausar) {
        const sim = pausar.querySelector('[data-confirmar]');
        const erro = pausar.querySelector('.janela-erro');
        desativar.addEventListener('click', () => { erro.hidden = true; pausar.showModal(); });
        pausar.addEventListener('click', (e) => { if (e.target === pausar) pausar.close(); });
        sim.addEventListener('click', async () => {
            sim.disabled = true;
            try {
                const r = await fetch(pausar.dataset.url, {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"resposta":"desativar"}',
                });
                const dados = await r.json().catch(() => ({}));
                if (dados.redirect) { location.href = dados.redirect; return; }
                throw new Error(dados.message || 'Não foi possível pausar. Tente de novo.');
            } catch (falha) {
                erro.textContent = falha instanceof TypeError ? 'Sem conexão. Tente de novo.' : falha.message;
                erro.hidden = false; // dentro da janela: o toast ficaria atrás do fundo escuro
                sim.disabled = false;
            }
        });
    }

    // Volta do Recadastro confirmado (/dashboard?recadastro=ok): avisa e limpa o endereço
    if (new URLSearchParams(location.search).get('recadastro') === 'ok') {
        avisar('Participação confirmada! Bom semestre.');
        history.replaceState(null, '', location.pathname);
    }

    // "Enviar vídeo para o time" (Figma 72:91) → seletor de arquivo → envio com progresso → "Obrigada por participar!"
    const videoBotao = document.getElementById('enviarVideo');
    const videoInput = document.getElementById('videoInput');
    if (videoBotao && videoInput) {
        const rotulo = videoBotao.querySelector('span');
        const original = rotulo.textContent;
        const status = document.getElementById('videoStatus');
        const maxMb = Number(videoBotao.dataset.maxMb);

        videoBotao.addEventListener('click', () => videoInput.click());
        videoInput.addEventListener('change', () => {
            const arquivo = videoInput.files[0];
            videoInput.value = '';
            if (!arquivo) return;
            if (arquivo.size > maxMb * 1024 * 1024) {  // evita esperar o envio inteiro para ouvir "não"
                avisar(`O vídeo deve ter no máximo ${maxMb} MB.`);
                return;
            }
            const corpo = new FormData();
            corpo.append('video', arquivo);
            // XHR e não fetch: só ele informa o progresso do envio, que num vídeo leva tempo
            const xhr = new XMLHttpRequest();
            xhr.open('POST', videoBotao.dataset.url);
            xhr.setRequestHeader('X-Requested-With', 'fetch');
            xhr.responseType = 'json';
            xhr.upload.onprogress = (e) => {
                if (e.lengthComputable) rotulo.textContent = `Enviando… ${Math.round((e.loaded / e.total) * 100)}%`;
            };
            const terminar = (mensagem) => {
                videoBotao.disabled = false;
                rotulo.textContent = original;
                status.textContent = '';
                avisar(mensagem);
            };
            xhr.onload = () => {
                const dados = xhr.response || {};
                if (xhr.status === 401 && dados.redirect) { location.href = dados.redirect; return; }
                if (xhr.status !== 200 || !dados.success) return terminar(dados.message || 'Não foi possível enviar. Tente de novo.');
                status.textContent = 'Vídeo enviado.';
                location.reload();  // o servidor mostra a tela "Obrigada por participar!"
            };
            xhr.onerror = () => terminar('Sem conexão. Tente de novo.');
            videoBotao.disabled = true;
            rotulo.textContent = 'Enviando… 0%';
            status.textContent = 'Enviando o vídeo.';
            xhr.send(corpo);
        });
    }

    // Voltar pelo navegador restaura a lista da memória (bfcache): recarrega para o selo "Solicitado" aparecer
    addEventListener('pageshow', (e) => {
        if (e.persisted && document.body.classList.contains('pagina-campanhas')) location.reload();
    });
})();
