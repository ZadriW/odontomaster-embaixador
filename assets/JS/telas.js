// Interações das telas novas: avisos de demonstração, "Ler mais" e o menu ☰.
(function () {
    const toast = document.getElementById('toast');
    let timer;

    function avisar(mensagem) {
        toast.textContent = mensagem;
        toast.classList.add('show');
        clearTimeout(timer);
        timer = setTimeout(() => toast.classList.remove('show'), 3000);
    }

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
