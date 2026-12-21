// Cadastro de novo embaixador (e Dados Pessoais e Recadastro, que reusam o formulário): envia o formulário e a foto.
// As regras de validação ficam no servidor; aqui só se mostra o erro que ele devolve, no campo certo.
(function () {
    const avisar = window.avisar;

    // Máscaras leves: o servidor aceita com ou sem pontuação
    const mascaras = {
        nascimento: (d) => d.slice(0, 8).replace(/^(\d{2})(\d)/, '$1/$2').replace(/^(\d{2}\/\d{2})(\d)/, '$1/$2'),
        cep: (d) => d.slice(0, 8).replace(/^(\d{5})(\d)/, '$1-$2'),
        telefone: (d) => d.slice(0, 11)
            .replace(/^(\d{2})(\d)/, '($1) $2')
            .replace(/(\d)(\d{4})$/, '$1-$2'),
    };

    const form = document.getElementById('cadastroForm') || document.getElementById('dadosForm')
        || document.getElementById('recadastroForm');
    if (form) {
        for (const nome of Object.keys(mascaras)) {
            form.elements[nome].addEventListener('input', (e) => {
                e.target.value = mascaras[nome](e.target.value.replace(/\D/g, ''));
            });
        }

        // Ao corrigir um campo, o erro dele some; o CPF é conferido de novo logo em seguida
        form.addEventListener('input', (e) => {
            limparErro(e.target);
            if (e.target.name === 'cpf') conferirCpf(false);
        });

        form.elements.cep.addEventListener('input', (e) => buscarCep(e.target.value.replace(/\D/g, '')));

        if (form.elements.cpf) form.elements.cpf.addEventListener('blur', () => conferirCpf(true));
    }

    // CPF conferido na hora (mesma regra do servidor): ao completar 11 números ou ao sair do campo
    function conferirCpf(saindo) {
        const d = form.elements.cpf.value.replace(/\D/g, '');
        if (!d || (!saindo && d.length < 11)) return;
        if (!cpfValido(d)) mostrarErro('cpf', d.length === 11 ? 'CPF inválido. Confira os números.' : 'CPF deve ter 11 números.', false);
    }

    // CEP → rua, bairro e cidade pela ViaCEP. Se a busca falhar, a pessoa preenche à mão: nada trava.
    let buscaCep;
    async function buscarCep(cep) {
        if (buscaCep) buscaCep.abort();
        if (cep.length !== 8) return;

        const { endereco, numero, bairro } = form.elements;
        const ajuda = document.getElementById('a-endereco');
        buscaCep = new AbortController();
        ajuda.textContent = 'Buscando endereço pelo CEP…';
        try {
            const r = await fetch(`https://viacep.com.br/ws/${cep}/json/`, { signal: buscaCep.signal });
            const dados = await r.json();
            if (!r.ok || dados.erro) {
                ajuda.textContent = '';
                mostrarErro('cep', 'CEP não encontrado. Confira os números ou preencha o endereço à mão.', false);
                return;
            }
            // Só troca o que está vazio ou foi preenchido por uma busca anterior: nunca apaga o que a pessoa digitou
            if (!bairro.value || bairro.dataset.auto) preencher(bairro, dados.bairro);
            if (!endereco.value || endereco.dataset.auto) {
                preencher(endereco, `${dados.logradouro || ''} - ${dados.localidade}/${dados.uf}`);
                // Com a rua, o próximo é o número; sem ela (CEP geral da cidade), a pessoa digita a rua primeiro
                if (dados.logradouro) numero.focus();
                else { endereco.focus(); endereco.setSelectionRange(0, 0); }
            }
            ajuda.textContent = `Endereço encontrado em ${dados.localidade}/${dados.uf}.${dados.logradouro ? '' : ' Complete com a rua.'}`;
        } catch (erro) {
            if (erro.name !== 'AbortError') ajuda.textContent = 'Não foi possível buscar o CEP. Preencha o endereço à mão.';
        }
    }

    // Dígitos verificadores do CPF; rejeita também os repetidos (111.111.111-11), que passam na conta
    function cpfValido(d) {
        if (!/^\d{11}$/.test(d) || /^(\d)\1{10}$/.test(d)) return false;
        for (const n of [9, 10]) {
            let soma = 0;
            for (let i = 0; i < n; i++) soma += Number(d[i]) * (n + 1 - i);
            const digito = (soma * 10) % 11 % 10;
            if (digito !== Number(d[n])) return false;
        }
        return true;
    }

    function preencher(campo, valor) {
        campo.value = valor;
        if (valor) campo.dataset.auto = 'sim'; else delete campo.dataset.auto;
        limparErro(campo);
    }

    if (form) {
        // Editar à mão um campo preenchido pelo CEP o torna da pessoa: uma nova busca não o sobrescreve
        for (const nome of ['endereco', 'bairro']) {
            form.elements[nome].addEventListener('input', (e) => { delete e.target.dataset.auto; });
        }

        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            const botao = form.querySelector('[type="submit"]');
            const dados = Object.fromEntries(new FormData(form));
            if (form.elements.termos) dados.termos = form.elements.termos.checked;
            const rotulo = botao.textContent;

            botao.disabled = true;
            botao.textContent = 'Enviando…';
            try {
                const resposta = await fetch(form.action, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(dados),
                });
                const json = await resposta.json();
                if (json.success || json.redirect) { // redirect sem success: recadastro já respondido
                    window.location.href = json.redirect;
                    return;
                }
                mostrarErro(json.campo, json.message);
            } catch {
                avisar('Não foi possível enviar agora. Confira sua conexão e tente de novo.');
            }
            botao.disabled = false;
            botao.textContent = rotulo;
        });
    }

    function limparErro(campo) {
        if (!campo || !campo.name) return;
        campo.removeAttribute('aria-invalid');
        const erro = document.getElementById('e-' + campo.name);
        if (erro) erro.textContent = '';
    }

    function mostrarErro(nome, mensagem, focar = true) {
        const campo = nome && form.elements[nome];
        const erro = nome && document.getElementById('e-' + nome);
        if (!campo || !erro) {
            avisar(mensagem || 'Não foi possível enviar agora.');
            return;
        }
        campo.setAttribute('aria-invalid', 'true');
        erro.textContent = mensagem;
        if (!focar) return;
        campo.focus();
        campo.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }

    // Foto do card, na tela de cadastro concluído
    const fotoBotao = document.getElementById('fotoBotao');
    const fotoInput = document.getElementById('fotoInput');
    if (fotoBotao && fotoInput) {
        const rotulo = fotoBotao.querySelector('span');
        fotoBotao.addEventListener('click', () => fotoInput.click());
        fotoInput.addEventListener('change', async () => {
            const arquivo = fotoInput.files[0];
            if (!arquivo) return;
            const corpo = new FormData();
            corpo.append('foto', arquivo);

            fotoBotao.disabled = true;
            rotulo.textContent = 'Enviando foto…';
            try {
                const resposta = await fetch(fotoBotao.dataset.url, { method: 'POST', body: corpo });
                const json = await resposta.json();
                avisar(json.message);
                if (json.success) {
                    fotoBotao.dataset.enviada = 'sim';
                    mostrarMiniatura();
                }
            } catch {
                avisar('Não foi possível enviar a foto. Tente de novo.');
            }
            rotulo.textContent = fotoBotao.dataset.enviada ? 'Trocar minha foto' : 'Envie sua melhor foto';
            fotoBotao.disabled = false;
            fotoInput.value = '';
        });
    }

    // Dados Pessoais: desistir da alteração que ainda aguarda o time
    const cancelar = document.getElementById('cancelarAlteracao');
    if (cancelar) {
        cancelar.addEventListener('click', async () => {
            cancelar.disabled = true;
            try {
                const r = await fetch(cancelar.dataset.url, { method: 'DELETE' });
                if (r.ok) return location.reload();
                avisar((await r.json()).message);
            } catch {
                avisar('Não foi possível cancelar agora. Tente de novo.');
            }
            cancelar.disabled = false;
        });
    }

    // Miniatura circular da foto enviada → foto inteira numa janela (dialog nativo: Esc e foco já vêm prontos)
    const miniatura = document.getElementById('fotoMiniatura');
    const janela = document.getElementById('fotoJanela');
    function mostrarMiniatura() {
        // ?v= força o navegador a buscar a foto nova quando ela é trocada
        miniatura.querySelector('img').src = `${fotoBotao.dataset.url}?v=${Date.now()}`;
        miniatura.hidden = false;
    }
    if (miniatura && janela) {
        miniatura.addEventListener('click', () => {
            janela.querySelector('img').src = miniatura.querySelector('img').src;
            janela.showModal();
        });
        // Clique fora da foto (no fundo escurecido) fecha
        janela.addEventListener('click', (e) => { if (e.target === janela) janela.close(); });
    }
})();
