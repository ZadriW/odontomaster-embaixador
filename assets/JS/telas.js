// Interações das telas novas: avisos de demonstração, "Ler mais", o menu ☰ e a inscrição em campanha.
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

    function fecharMenus(exceto) {
        for (const menu of document.getElementsByClassName('menu')) {
            if (menu !== exceto) menu.open = false;
        }
    }

    document.addEventListener('click', (e) => {
        const aviso = e.target.closest('[data-aviso]');
        if (aviso) avisar(aviso.dataset.aviso);

        const lerMais = e.target.closest('.ler-mais');
        if (lerMais) {
            const texto = document.getElementById(lerMais.getAttribute('aria-controls'));
            const aberto = texto.classList.toggle('aberto');
            lerMais.setAttribute('aria-expanded', String(aberto));
            lerMais.textContent = aberto ? '−Ler menos' : '+Ler mais';
        }

        fecharMenus(e.target.closest('.menu'));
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

    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        for (const menu of document.getElementsByClassName('menu')) {
            if (menu.open) {
                menu.open = false;
                menu.querySelector('summary').focus();
            }
        }
    });
})();
