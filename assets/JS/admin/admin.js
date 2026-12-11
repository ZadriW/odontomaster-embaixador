// ==================== DADOS DO DASHBOARD (embaixadores) ====================
// Preenchido em admin/dashboard.html via window.__ADMIN_USERS_INITIAL__; atualizado em refreshUsers.
let dashboardUsers = [];
if (typeof window !== 'undefined' && Array.isArray(window.__ADMIN_USERS_INITIAL__)) {
    dashboardUsers = window.__ADMIN_USERS_INITIAL__.slice();
    try {
        delete window.__ADMIN_USERS_INITIAL__;
    } catch (e) {}
}
/** sales_desc | sales_asc | sales_semester_desc | name_asc | recent_desc */
let currentSortMode = 'recent_desc';
let currentDateFrom = '';
let currentDateTo = '';
let pendingSortMode = 'recent_desc';
let paginaEmbaixadores = 1;

// ==================== ADMIN LOGIN ====================

document.addEventListener('DOMContentLoaded', function() {
    // Admin Login Form
    const adminLoginForm = document.getElementById('adminLoginForm');
    if (adminLoginForm) {
        adminLoginForm.addEventListener('submit', handleAdminLogin);
        
        // Toggle password visibility
        const toggleBtn = document.querySelector('.toggle-password');
        if (toggleBtn) {
            toggleBtn.addEventListener('click', togglePassword);
        }
    }
    
    // Dashboard functionality
    const menuToggle = document.getElementById('menuToggle');
    if (menuToggle) {
        menuToggle.addEventListener('click', toggleSidebar);
    }
    
    // Search functionality
    const searchInput = document.getElementById('searchInput');
    if (searchInput) {
        searchInput.addEventListener('input', handleSearch);
    }
    
    // Refresh button
    const refreshBtn = document.getElementById('refreshBtn');
    if (refreshBtn) {
        refreshBtn.addEventListener('click', refreshUsers);
    }

    const exportPdfBtn = document.getElementById('exportPdfBtn');
    if (exportPdfBtn) {
        exportPdfBtn.addEventListener('click', exportEmbaixadoresPdf);
    }

    const exportCsvBtn = document.getElementById('exportCsvBtn');
    if (exportCsvBtn) {
        exportCsvBtn.addEventListener('click', exportEmbaixadoresCsv);
    }
    
    // Add user button
    const addUserBtn = document.getElementById('addUserBtn');
    if (addUserBtn) {
        addUserBtn.addEventListener('click', openCreateModal);
    }
    
    // Create form
    const createForm = document.getElementById('createForm');
    if (createForm) {
        createForm.addEventListener('submit', handleCreateSubmit);
        
        // Máscara de CPF no input de criação
        const createCpfInput = document.getElementById('createCpf');
        if (createCpfInput) {
            createCpfInput.addEventListener('input', function(e) {
                let value = e.target.value.replace(/\D/g, '');
                if (value.length <= 11) {
                    value = value.replace(/(\d{3})(\d)/, '$1.$2');
                    value = value.replace(/(\d{3})(\d)/, '$1.$2');
                    value = value.replace(/(\d{3})(\d{1,2})$/, '$1-$2');
                    e.target.value = value;
                }
            });
        }
    }
    
    // Edit form
    const editForm = document.getElementById('editForm');
    if (editForm) {
        editForm.addEventListener('submit', handleEditSubmit);
        
        // Currency input formatting
        const salesInput = document.getElementById('editSales');
        const goalInput = document.getElementById('editGoal');
        
        if (salesInput) {
            salesInput.addEventListener('input', formatCurrencyInput);
            salesInput.addEventListener('blur', formatCurrencyBlur);
        }
        
        if (goalInput) {
            goalInput.addEventListener('input', formatCurrencyInput);
            goalInput.addEventListener('blur', formatCurrencyBlur);
        }
    }

    // Add List form
    const addListForm = document.getElementById('addListForm');
    if (addListForm) {
        addListForm.addEventListener('submit', handleAddListSubmit);

        const addListValueInput = document.getElementById('addListValue');
        if (addListValueInput) {
            addListValueInput.addEventListener('input', formatCurrencyInput);
            addListValueInput.addEventListener('blur', formatCurrencyBlur);
        }
    }

    // Clique na linha da tabela de usuários para abrir histórico
    const usersTableBody = document.getElementById('usersTableBody');
    if (usersTableBody) {
        usersTableBody.addEventListener('click', function(e) {
            // Ignorar cliques em botões de ação (editar/excluir)
            const actionBtn = e.target.closest('.action-btn, a');  // o nome é link para a ficha
            if (actionBtn) {
                return;
            }
            const row = e.target.closest('tr[data-user-id]');
            if (!row) return;
            const userId = row.getAttribute('data-user-id');
            if (!userId) return;
            openHistoryModal(userId);
        });
    }

    initEmbaixadoresFilterUI();

    if (document.getElementById('usersTableBody')) {
        const params = new URLSearchParams(location.search);
        if (params.has('q') && searchInput) searchInput.value = params.get('q');
        refreshFilteredTable();
        if (params.has('embaixador')) openHistoryModal(params.get('embaixador'));
        if (params.has('editar')) openEditModal(params.get('editar'));  // vindo da ficha do embaixador
        if (['q', 'embaixador', 'editar'].some((p) => params.has(p))) history.replaceState(null, '', location.pathname);
    }
});

// ==================== LOGIN FUNCTIONS ====================

async function handleAdminLogin(e) {
    e.preventDefault();
    
    const submitBtn = e.target.querySelector('.submit-btn');
    submitBtn.classList.add('loading');
    
    const formData = {
        username: document.getElementById('username').value,
        password: document.getElementById('password').value
    };
    
    try {
        const response = await fetch('/admin/login', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(formData)
        });
        
        const data = await response.json();
        
        if (data.success) {
            showToast(data.message, 'success');
            setTimeout(() => {
                window.location.href = data.redirect || '/admin/dashboard';
            }, 1000);
        } else {
            showToast(data.message, 'error');
        }
    } catch (error) {
        showToast('Erro ao conectar com o servidor!', 'error');
    } finally {
        submitBtn.classList.remove('loading');
    }
}

function togglePassword() {
    const input = this.parentElement.querySelector('input');
    const eyeOpen = this.querySelector('.eye-open');
    const eyeClosed = this.querySelector('.eye-closed');
    
    if (input.type === 'password') {
        input.type = 'text';
        eyeOpen.classList.add('hidden');
        eyeClosed.classList.remove('hidden');
    } else {
        input.type = 'password';
        eyeOpen.classList.remove('hidden');
        eyeClosed.classList.add('hidden');
    }
}

// ==================== DASHBOARD FUNCTIONS ====================

function toggleSidebar() {
    const sidebar = document.querySelector('.sidebar');
    const mainContent = document.querySelector('.main-content');
    
    sidebar.classList.toggle('show');
    mainContent.classList.toggle('expanded');
}

function getSearchTerm() {
    const searchInput = document.getElementById('searchInput');
    return normalizarBusca(searchInput?.value || '').trim();
}

function userMatchesSearch(user, searchTerm) {
    if (!searchTerm) return true;
    if (normalizarBusca(`${user.name} ${user.cpf} ${user.coupon}`).includes(searchTerm)) return true;
    const digitos = searchTerm.replace(/\D/g, '');  // CPF digitado sem pontos e traço
    return digitos.length >= 3 && String(user.cpf || '').replace(/\D/g, '').includes(digitos);
}

function handleSearch(e) {
    paginaEmbaixadores = 1;
    refreshFilteredTable();
}

function sortEmbaixadores(users, mode) {
    const list = users.slice();
    const salesValue = (user) => {
        if (hasDateRangeFilter()) {
            return Number(user.sales_in_period) || 0;
        }
        if (mode === 'sales_semester_desc') {
            return Number(user.sales_last_semester) || 0;
        }
        return Number(user.total_sales) || 0;
    };
    const comparators = {
        sales_desc: (a, b) => salesValue(b) - salesValue(a),
        sales_asc: (a, b) => salesValue(a) - salesValue(b),
        sales_semester_desc: (a, b) => salesValue(b) - salesValue(a),
        name_asc: (a, b) => (a.name || '').localeCompare(b.name || '', 'pt-BR', { sensitivity: 'base' }),
        recent_desc: (a, b) => (Number(b.id) || 0) - (Number(a.id) || 0)
    };
    const fn = comparators[mode] || comparators.recent_desc;
    list.sort(fn);
    return list;
}

function hasDateRangeFilter() {
    return Boolean(currentDateFrom || currentDateTo);
}

function hasActiveFilters() {
    return currentSortMode !== 'recent_desc' || hasDateRangeFilter();
}

function formatFilterDateLabel(isoDate) {
    if (!isoDate) return '';
    const [year, month, day] = isoDate.split('-');
    if (!year || !month || !day) return isoDate;
    return `${day}/${month}/${year}`;
}

function applyCurrentSort(users) {
    let list = sortEmbaixadores(users, currentSortMode);
    if (hasDateRangeFilter()) {
        list = list.filter(user => (Number(user.sales_in_period) || 0) > 0);
    } else if (currentSortMode === 'sales_semester_desc') {
        list = list.filter(user => (Number(user.sales_last_semester) || 0) > 0);
    }
    return list;
}

function refreshFilteredTable() {
    const pagina = paginar(getFilteredUsers(), paginaEmbaixadores);
    paginaEmbaixadores = pagina.pagina;
    updateUsersTable(pagina.itens);
    renderizarPaginacao(document.getElementById('paginacaoEmbaixadores'), pagina, (nova) => {
        paginaEmbaixadores = nova;
        refreshFilteredTable();
    });
    syncFilterButtonState();
}

function syncFilterOptionActive(mode) {
    const selected = mode || pendingSortMode || currentSortMode;
    document.querySelectorAll('#filterModal .filter-option[data-sort]').forEach(btn => {
        btn.classList.toggle('is-active', btn.getAttribute('data-sort') === selected);
    });
}

function syncFilterButtonState() {
    const toggle = document.getElementById('filterToggleBtn');
    if (!toggle) return;
    toggle.classList.toggle('is-active', hasActiveFilters());
    toggle.setAttribute('aria-expanded', document.getElementById('filterModal')?.classList.contains('show') ? 'true' : 'false');
}

function fillFilterFormFromState() {
    pendingSortMode = currentSortMode;
    const fromInput = document.getElementById('filterDateFrom');
    const toInput = document.getElementById('filterDateTo');
    if (fromInput) fromInput.value = currentDateFrom || '';
    if (toInput) toInput.value = currentDateTo || '';
    syncFilterOptionActive(currentSortMode);
}

function openFilterModal() {
    const modal = document.getElementById('filterModal');
    if (!modal) return;
    fillFilterFormFromState();
    modal.classList.add('show');
    const toggle = document.getElementById('filterToggleBtn');
    if (toggle) toggle.classList.add('open');
    syncFilterButtonState();
}

function closeFilterModal() {
    const modal = document.getElementById('filterModal');
    if (modal) {
        modal.classList.remove('show');
    }
    const toggle = document.getElementById('filterToggleBtn');
    if (toggle) toggle.classList.remove('open');
    syncFilterButtonState();
}

function toISODate(date) {
    const pad = (value) => String(value).padStart(2, '0');
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function fillLastSemesterDates() {
    const to = new Date();
    const from = new Date();
    from.setDate(from.getDate() - 182);
    const fromInput = document.getElementById('filterDateFrom');
    const toInput = document.getElementById('filterDateTo');
    if (fromInput) fromInput.value = toISODate(from);
    if (toInput) toInput.value = toISODate(to);
}

async function loadSalesInPeriod(start, end) {
    const params = new URLSearchParams();
    if (start) params.set('start', start);
    if (end) params.set('end', end);

    const response = await fetch(`/admin/api/users/sales-period?${params.toString()}`, {
        credentials: 'same-origin',
        headers: { 'Accept': 'application/json' }
    });

    if (!response.ok) {
        let message = 'Erro ao filtrar vendas por período!';
        try {
            const errorData = await response.json();
            message = errorData.message || message;
            if (response.status === 401 || response.status === 403) {
                fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                    .finally(() => {
                        window.location.href = errorData.redirect || '/admin/login';
                    });
            }
        } catch {
            if (response.redirected || response.status === 302) {
                window.location.href = '/admin/login';
            }
        }
        throw new Error(message);
    }

    const salesMap = await response.json();
    dashboardUsers.forEach(user => {
        const key = String(user.id);
        user.sales_in_period = Number(salesMap[key] ?? salesMap[user.id] ?? 0);
    });
}

async function applyEmbaixadoresFilter(e) {
    if (e) e.preventDefault();

    const fromInput = document.getElementById('filterDateFrom');
    const toInput = document.getElementById('filterDateTo');
    const dateFrom = (fromInput?.value || '').trim();
    const dateTo = (toInput?.value || '').trim();

    if (dateFrom && dateTo && dateFrom > dateTo) {
        showToast('A data inicial deve ser anterior à data final!', 'error');
        return;
    }

    const applyBtn = document.getElementById('filterApplyBtn');
    if (applyBtn) {
        applyBtn.disabled = true;
        applyBtn.innerHTML = `
            <svg class="spin" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
            Aplicando...
        `;
    }

    try {
        currentSortMode = pendingSortMode || 'recent_desc';
        currentDateFrom = dateFrom;
        currentDateTo = dateTo;

        if (hasDateRangeFilter()) {
            await loadSalesInPeriod(currentDateFrom, currentDateTo);
        } else {
            dashboardUsers.forEach(user => {
                user.sales_in_period = 0;
            });
        }

        paginaEmbaixadores = 1;
        refreshFilteredTable();
        closeFilterModal();
        showToast('Filtro aplicado com sucesso!', 'success');
    } catch (error) {
        showToast(error.message || 'Erro ao aplicar filtro!', 'error');
    } finally {
        if (applyBtn) {
            applyBtn.disabled = false;
            applyBtn.innerHTML = `
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
                </svg>
                Aplicar filtro
            `;
        }
    }
}

function clearEmbaixadoresFilter() {
    pendingSortMode = 'recent_desc';
    currentSortMode = 'recent_desc';
    currentDateFrom = '';
    currentDateTo = '';
    dashboardUsers.forEach(user => {
        user.sales_in_period = 0;
    });
    fillFilterFormFromState();
    paginaEmbaixadores = 1;
    refreshFilteredTable();
    closeFilterModal();
    showToast('Filtros limpos!', 'success');
}

function initEmbaixadoresFilterUI() {
    const toggle = document.getElementById('filterToggleBtn');
    const modal = document.getElementById('filterModal');
    const form = document.getElementById('filterForm');
    if (!toggle || !modal || !form) return;

    syncFilterOptionActive(currentSortMode);
    syncFilterButtonState();

    toggle.addEventListener('click', function(e) {
        e.stopPropagation();
        if (modal.classList.contains('show')) {
            closeFilterModal();
        } else {
            openFilterModal();
        }
    });

    modal.querySelectorAll('.filter-option[data-sort]').forEach(btn => {
        btn.addEventListener('click', function() {
            pendingSortMode = btn.getAttribute('data-sort') || 'recent_desc';
            syncFilterOptionActive(pendingSortMode);
        });
    });

    form.addEventListener('submit', applyEmbaixadoresFilter);

    const clearBtn = document.getElementById('filterClearBtn');
    if (clearBtn) {
        clearBtn.addEventListener('click', clearEmbaixadoresFilter);
    }

    const presetBtn = document.getElementById('filterLastSemesterBtn');
    if (presetBtn) {
        presetBtn.addEventListener('click', fillLastSemesterDates);
    }

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape' && modal.classList.contains('show')) {
            closeFilterModal();
        }
    });
}

async function refreshUsers() {
    const refreshBtn = document.getElementById('refreshBtn');
    refreshBtn.disabled = true;
    refreshBtn.innerHTML = `
        <svg class="spin" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
        </svg>
        Atualizando...
    `;
    
    try {
        const response = await fetch('/admin/api/users', {
            credentials: 'same-origin'
        });
        
        if (!response.ok) {
            // Tentar parsear erro JSON
            try {
                const errorData = await response.json();
                showToast(errorData.message || 'Erro ao carregar dados!', 'error');
                // Se for erro de autenticação, redirecionar para login
                if (response.status === 401 || response.status === 403) {
                    // Fazer logout e redirecionar imediatamente
                    fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                        .finally(() => {
                            window.location.href = errorData.redirect || '/admin/login';
                        });
                    return;
                }
            } catch {
                // Se não conseguir parsear JSON, verificar se é redirect
                if (response.redirected || response.status === 302) {
                    window.location.href = '/admin/login';
                    return;
                }
                showToast('Erro ao carregar dados!', 'error');
            }
            return;
        }
        
        const users = await response.json();
        dashboardUsers = users;
        if (hasDateRangeFilter()) {
            await loadSalesInPeriod(currentDateFrom, currentDateTo);
        }
        refreshFilteredTable();
        updateStats(users);
        showToast('Dados atualizados com sucesso!', 'success');
    } catch (error) {
        console.error('Erro ao atualizar dados:', error);
        showToast('Erro ao atualizar dados!', 'error');
    } finally {
        refreshBtn.disabled = false;
        refreshBtn.innerHTML = `
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
            Atualizar
        `;
    }
}

/** Escapa string para uso dentro de aspas simples em atributo onclick inline */
function escapeJsSingleQuoted(str) {
    return String(str ?? '')
        .replace(/\\/g, '\\\\')
        .replace(/'/g, "\\'")
        .replace(/\r?\n/g, ' ');
}

function updateUsersTable(users) {
    const tbody = document.getElementById('usersTableBody');
    if (!tbody) return;

    if (!users.length) {
        let emptyMessage = 'Nenhum embaixador encontrado.';
        if (!dashboardUsers.length) {
            emptyMessage = 'Nenhum embaixador cadastrado ainda.';
        } else if (getSearchTerm()) {
            emptyMessage = 'Nenhum embaixador encontrado para a busca.';
        } else if (hasDateRangeFilter()) {
            emptyMessage = 'Nenhum embaixador com vendas no período selecionado.';
        } else if (currentSortMode === 'sales_semester_desc') {
            emptyMessage = 'Nenhum embaixador com vendas nos últimos 6 meses.';
        }
        tbody.innerHTML = `
            <tr>
                <td colspan="6" class="history-empty">${emptyMessage}</td>
            </tr>
        `;
        return;
    }
    
    tbody.innerHTML = users.map(user => {
        const ts = Number(user.total_sales) || 0;
        const goal = Number(user.goal) > 0 ? Number(user.goal) : 0;
        const progressPct = goal > 0 ? (ts / goal) * 100 : 0;
        const nameForOnclick = escapeHtml(escapeJsSingleQuoted(user.name));
        let periodHint = '';
        if (hasDateRangeFilter()) {
            const fromLabel = formatFilterDateLabel(currentDateFrom);
            const toLabel = formatFilterDateLabel(currentDateTo);
            let periodLabel = 'Período';
            if (fromLabel && toLabel) {
                periodLabel = `${fromLabel} a ${toLabel}`;
            } else if (fromLabel) {
                periodLabel = `Desde ${fromLabel}`;
            } else if (toLabel) {
                periodLabel = `Até ${toLabel}`;
            }
            periodHint = `<span class="semester-sales-hint">${periodLabel}: R$ ${formatCurrency(user.sales_in_period || 0)}</span>`;
        } else if (currentSortMode === 'sales_semester_desc') {
            periodHint = `<span class="semester-sales-hint">Semestre: R$ ${formatCurrency(user.sales_last_semester || 0)}</span>`;
        }

        return `
        <tr data-user-id="${user.id}">
            <td>
                <div class="user-info">
                    ${avatarEmbaixador(user.name, fotoEmbaixador(user))}
                    <div class="user-details">
                        <a class="user-name" href="/admin/embaixadores/${user.id}" title="Ver ficha">${escapeHtml(user.name)}</a>
                        <span class="user-cpf">${escapeHtml(user.cpf)}</span>
                    </div>
                </div>
            </td>
            <td>
                <span class="coupon-badge">${escapeHtml(user.coupon)}</span>
            </td>
            <td>
                <div class="sales-cell">
                    <span class="sales-value">${formatCurrency(user.total_sales)}</span>
                    ${periodHint}
                </div>
            </td>
            <td>
                <span class="lists-value">${user.total_lists}</span>
            </td>
            <td>
                <div class="progress-cell">
                    <div class="mini-progress">
                        <div class="mini-progress-bar" style="width: ${progressPct.toFixed(1)}%"></div>
                    </div>
                    <span class="progress-text">${progressPct.toFixed(1)}%</span>
                </div>
            </td>
            <td>
                <div class="action-buttons">
                    <button type="button" class="action-btn add-list" onclick="openAddListModal(${user.id}, '${nameForOnclick}')" title="Cadastrar lista">
                        <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4" />
                        </svg>
                    </button>
                    <button type="button" class="action-btn edit" onclick="openEditModal(${user.id})" title="Editar">
                        <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                        </svg>
                    </button>
                    <button type="button" class="action-btn delete" onclick="confirmDelete(${user.id}, '${nameForOnclick}')" title="Excluir">
                        <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                        </svg>
                    </button>
                </div>
            </td>
        </tr>
    `;
    }).join('');
}

function updateStats(users) {
    const totalUsers = users.length;
    const totalSales = users.reduce((sum, u) => sum + u.total_sales, 0);
    const totalLists = users.reduce((sum, u) => sum + u.total_lists, 0);
    
    const statUsers = document.getElementById('statUsers');
    const statSales = document.getElementById('statSales');
    const statLists = document.getElementById('statLists');
    
    if (statUsers) statUsers.textContent = totalUsers;
    if (statSales) statSales.textContent = formatCurrency(totalSales);
    if (statLists) statLists.textContent = totalLists;
}

// ==================== EXPORT FUNCTIONS ====================

function getUserProgressPercent(user) {
    const goal = Number(user.goal) > 0 ? Number(user.goal) : 0;
    const totalSales = Number(user.total_sales) || 0;
    return goal > 0 ? (totalSales / goal) * 100 : 0;
}

function formatExportUserLabel(user) {
    const name = (user.name || '').trim();
    const cpf = (user.cpf || '').trim();
    if (name && cpf) {
        return `${name} (${cpf})`;
    }
    return name || cpf || '-';
}

function getSortModeLabel(mode) {
    const labels = {
        sales_desc: 'Vendas (maior)',
        sales_asc: 'Vendas (menor)',
        sales_semester_desc: 'Vendas (último semestre)',
        name_asc: 'Nome',
        recent_desc: 'Mais recente'
    };
    return labels[mode] || 'Mais recente';
}

function getPeriodFilterLabel() {
    if (hasDateRangeFilter()) {
        const fromLabel = formatFilterDateLabel(currentDateFrom);
        const toLabel = formatFilterDateLabel(currentDateTo);
        if (fromLabel && toLabel) return `${fromLabel} a ${toLabel}`;
        if (fromLabel) return `Desde ${fromLabel}`;
        if (toLabel) return `Até ${toLabel}`;
    }
    if (currentSortMode === 'sales_semester_desc') {
        return 'Últimos 6 meses';
    }
    return '';
}

function usesPeriodSales() {
    return hasDateRangeFilter() || currentSortMode === 'sales_semester_desc';
}

function getFilteredSalesAmount(user) {
    if (hasDateRangeFilter()) {
        return Number(user.sales_in_period) || 0;
    }
    if (currentSortMode === 'sales_semester_desc') {
        return Number(user.sales_last_semester) || 0;
    }
    return Number(user.total_sales) || 0;
}

function getFilteredUsers() {
    let list = applyCurrentSort(dashboardUsers.slice());
    const searchTerm = getSearchTerm();
    if (searchTerm) {
        list = list.filter(user => userMatchesSearch(user, searchTerm));
    }
    return list;
}

function getExportFilterSummary() {
    const parts = [`Ordenação: ${getSortModeLabel(currentSortMode)}`];
    const periodLabel = getPeriodFilterLabel();
    if (periodLabel) {
        parts.push(`Período: ${periodLabel}`);
    }
    const searchTerm = getSearchTerm();
    if (searchTerm) {
        parts.push(`Busca: "${searchTerm}"`);
    }
    return parts.join('  |  ');
}

function getExportUsers() {
    const users = getFilteredUsers();
    if (!users.length) {
        showToast('Nenhum embaixador para exportar com o filtro atual!', 'error');
        return null;
    }
    return users;
}

function getExportColumnConfig() {
    if (usesPeriodSales()) {
        return {
            headers: ['Usuário', 'Cupom', 'Vendas no período (R$)', 'Vendas totais (R$)', 'Listas', 'Progresso'],
            buildRow(user, forPdf) {
                const progress = getUserProgressPercent(user);
                const periodSales = getFilteredSalesAmount(user);
                const progressLabel = forPdf
                    ? `${progress.toFixed(1)}%`
                    : `${progress.toFixed(1).replace('.', ',')}%`;
                return [
                    formatExportUserLabel(user),
                    user.coupon || (forPdf ? '-' : ''),
                    forPdf ? `R$ ${formatCurrency(periodSales)}` : formatCurrency(periodSales),
                    forPdf ? `R$ ${formatCurrency(user.total_sales || 0)}` : formatCurrency(user.total_sales || 0),
                    String(user.total_lists || 0),
                    progressLabel
                ];
            }
        };
    }

    return {
        headers: ['Usuário', 'Cupom', 'Vendas (R$)', 'Listas', 'Progresso'],
        buildRow(user, forPdf) {
            const progress = getUserProgressPercent(user);
            const progressLabel = forPdf
                ? `${progress.toFixed(1)}%`
                : `${progress.toFixed(1).replace('.', ',')}%`;
            return [
                formatExportUserLabel(user),
                user.coupon || (forPdf ? '-' : ''),
                forPdf ? `R$ ${formatCurrency(user.total_sales || 0)}` : formatCurrency(user.total_sales || 0),
                String(user.total_lists || 0),
                progressLabel
            ];
        }
    };
}

function formatExportFileDate() {
    const now = new Date();
    const pad = (value) => String(value).padStart(2, '0');
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}`;
}

function escapeCsvValue(value) {
    const str = String(value ?? '');
    return `"${str.replace(/"/g, '""')}"`;
}

function buildCsvRow(cells) {
    return cells.map(escapeCsvValue).join(';');
}

/** UTF-16 LE + BOM: Excel no Windows interpreta acentuação pt-BR corretamente */
function createUtf16LeCsvBlob(content) {
    const buffer = new ArrayBuffer((content.length + 1) * 2);
    const view = new DataView(buffer);
    view.setUint16(0, 0xFEFF, true);
    for (let i = 0; i < content.length; i++) {
        view.setUint16(2 + i * 2, content.charCodeAt(i), true);
    }
    return new Blob([buffer], { type: 'text/csv;charset=utf-16le;' });
}

function exportEmbaixadoresCsv() {
    const users = getExportUsers();
    if (!users) return;

    const columns = getExportColumnConfig();
    const filterSummary = getExportFilterSummary();
    const rows = users.map(user => columns.buildRow(user, false));

    const csvContent = [
        'sep=;',
        buildCsvRow(['Filtro aplicado', filterSummary]),
        buildCsvRow(columns.headers),
        ...rows.map(row => buildCsvRow(row))
    ].join('\r\n');

    const blob = createUtf16LeCsvBlob(csvContent);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `embaixadores_odonto_master_${formatExportFileDate()}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);

    showToast('Planilha CSV exportada com o filtro atual!', 'success');
}

function exportEmbaixadoresPdf() {
    const users = getExportUsers();
    if (!users) return;

    if (typeof window.jspdf === 'undefined' || typeof window.jspdf.jsPDF === 'undefined') {
        showToast('Biblioteca de PDF não carregada. Recarregue a página.', 'error');
        return;
    }

    const exportBtn = document.getElementById('exportPdfBtn');
    if (exportBtn) exportBtn.disabled = true;

    try {
        const { jsPDF } = window.jspdf;
        const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
        const pageWidth = doc.internal.pageSize.getWidth();
        const pageHeight = doc.internal.pageSize.getHeight();
        const generatedAt = new Date().toLocaleString('pt-BR');
        const columns = getExportColumnConfig();
        const filterSummary = getExportFilterSummary();
        const periodSales = usesPeriodSales();
        const totalFilteredSales = users.reduce((sum, user) => sum + getFilteredSalesAmount(user), 0);
        const totalSales = users.reduce((sum, user) => sum + (Number(user.total_sales) || 0), 0);
        const totalLists = users.reduce((sum, user) => sum + (Number(user.total_lists) || 0), 0);
        const salesLabel = periodSales ? 'Vendas no período' : 'Vendas';

        doc.setFillColor(26, 86, 219);
        doc.rect(0, 0, pageWidth, 30, 'F');

        doc.setFillColor(245, 158, 11);
        doc.rect(0, 30, pageWidth, 1.2, 'F');

        doc.setTextColor(255, 255, 255);
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(18);
        doc.text('Odonto Master — Relatório de Embaixadores', 14, 14);

        doc.setFont('helvetica', 'normal');
        doc.setFontSize(10);
        doc.text(`Gerado em ${generatedAt}`, 14, 22);

        doc.setTextColor(15, 23, 42);
        doc.setFontSize(9);
        const summaryLines = doc.splitTextToSize(`Filtro: ${filterSummary}`, pageWidth - 28);
        doc.text(summaryLines, 14, 38);

        const totalsY = 38 + (summaryLines.length * 5) + 2;
        doc.text(
            `Total: ${users.length} embaixadores  |  ${salesLabel}: R$ ${formatCurrency(totalFilteredSales)}${periodSales ? `  |  Vendas totais: R$ ${formatCurrency(totalSales)}` : ''}  |  Listas vendidas: ${totalLists}`,
            14,
            totalsY
        );

        const tableBody = users.map(user => columns.buildRow(user, true));
        const tableStartY = totalsY + 6;
        const progressColumnIndex = columns.headers.length - 1;

        doc.autoTable({
            startY: tableStartY,
            head: [columns.headers],
            body: tableBody,
            theme: 'grid',
            margin: { left: 14, right: 14 },
            headStyles: {
                fillColor: [26, 86, 219],
                textColor: [255, 255, 255],
                fontStyle: 'bold',
                halign: 'left',
                lineColor: [59, 130, 246],
                lineWidth: 0.2
            },
            alternateRowStyles: {
                fillColor: [241, 245, 249]
            },
            styles: {
                font: 'helvetica',
                fontSize: 8,
                cellPadding: 3.5,
                textColor: [15, 23, 42],
                lineColor: [226, 232, 240],
                lineWidth: 0.2,
                valign: 'middle'
            },
            columnStyles: periodSales
                ? {
                    0: { cellWidth: 62 },
                    1: { cellWidth: 36, fontStyle: 'bold', textColor: [180, 120, 0] },
                    2: { halign: 'right', cellWidth: 38 },
                    3: { halign: 'right', cellWidth: 36 },
                    4: { halign: 'center', cellWidth: 20 },
                    5: { halign: 'center', cellWidth: 26, fontStyle: 'bold' }
                }
                : {
                    0: { cellWidth: 78 },
                    1: { cellWidth: 42, fontStyle: 'bold', textColor: [180, 120, 0] },
                    2: { halign: 'right', cellWidth: 38 },
                    3: { halign: 'center', cellWidth: 22 },
                    4: { halign: 'center', cellWidth: 28, fontStyle: 'bold' }
                },
            didParseCell(data) {
                if (data.section !== 'body' || data.column.index !== progressColumnIndex) return;
                const progressValue = parseFloat(String(data.cell.raw).replace('%', '').replace(',', '.'));
                if (Number.isNaN(progressValue)) return;
                if (progressValue >= 100) {
                    data.cell.styles.textColor = [16, 185, 129];
                } else if (progressValue >= 50) {
                    data.cell.styles.textColor = [59, 130, 246];
                } else {
                    data.cell.styles.textColor = [100, 116, 139];
                }
            }
        });

        const pageCount = doc.internal.getNumberOfPages();
        for (let page = 1; page <= pageCount; page += 1) {
            doc.setPage(page);
            doc.setFontSize(8);
            doc.setTextColor(100, 116, 139);
            doc.text(`Página ${page} de ${pageCount}`, pageWidth - 28, pageHeight - 8);
            doc.text('Programa Embaixador Odonto Master', 14, pageHeight - 8);
        }

        doc.save(`embaixadores_odonto_master_${formatExportFileDate()}.pdf`);
        showToast('PDF exportado com o filtro atual!', 'success');
    } catch (error) {
        console.error('Erro ao exportar PDF:', error);
        showToast('Erro ao gerar o PDF. Tente novamente.', 'error');
    } finally {
        if (exportBtn) exportBtn.disabled = false;
    }
}

// ==================== CREATE MODAL ====================

function openCreateModal() {
    const modal = document.getElementById('createModal');
    const form = document.getElementById('createForm');
    if (form) {
        form.reset();
    }
    modal.classList.add('show');
}

function closeCreateModal() {
    const modal = document.getElementById('createModal');
    modal.classList.remove('show');
    const form = document.getElementById('createForm');
    if (form) {
        form.reset();
    }
}

async function handleCreateSubmit(e) {
    e.preventDefault();
    
    const name = document.getElementById('createName').value.trim();
    let cpf = document.getElementById('createCpf').value.trim();
    const password = document.getElementById('createPassword').value;
    const campanhaId = document.getElementById('createCampanha')?.value || null;
    
    if (!name || !cpf || !password) {
        showToast('Todos os campos são obrigatórios!', 'error');
        return;
    }
    
    // Remover formatação do CPF para validação
    cpf = cpf.replace(/\D/g, '');
    
    if (cpf.length !== 11) {
        showToast('CPF deve conter 11 dígitos!', 'error');
        return;
    }
    
    if (password.length < 6) {
        showToast('A senha deve ter pelo menos 6 caracteres!', 'error');
        return;
    }
    
    const submitBtn = e.target.querySelector('button[type="submit"]') || document.querySelector('#createForm button.btn-primary');
    if (!submitBtn) {
        showToast('Erro ao encontrar botão de envio!', 'error');
        return;
    }
    
    submitBtn.disabled = true;
    submitBtn.innerHTML = `
        <svg class="spin" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
        </svg>
        Criando...
    `;
    
    try {
        const response = await fetch('/admin/api/user', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            credentials: 'same-origin',
            body: JSON.stringify({
                name: name,
                cpf: cpf,
                password: password,
                campanha_id: campanhaId
            })
        });
        
        // Verificar se a resposta foi bem-sucedida
        if (!response.ok) {
            // Tentar parsear a mensagem de erro do servidor
            try {
                const errorData = await response.json();
                showToast(errorData.message || 'Erro ao criar usuário!', 'error');
                if (response.status === 401 || response.status === 403) {
                    fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                        .finally(() => {
                            window.location.href = '/admin/login';
                        });
                    return;
                }
            } catch (parseError) {
                if (response.redirected || response.status === 302) {
                    window.location.href = '/admin/login';
                    return;
                }
                showToast(`Erro ${response.status}: ${response.statusText}`, 'error');
            }
            return;
        }
        
        const data = await response.json();
        
        if (data.success) {
            showToast(data.message, 'success');
            closeCreateModal();
            refreshUsers();
        } else {
            showToast(data.message || 'Erro ao criar usuário!', 'error');
        }
    } catch (error) {
        console.error('Erro ao criar usuário:', error);
        showToast('Erro ao conectar com o servidor!', 'error');
    } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
            </svg>
            Criar Embaixador
        `;
    }
}

// Close create modal when clicking outside
document.addEventListener('click', (e) => {
    const createModal = document.getElementById('createModal');
    if (createModal && e.target === createModal) {
        closeCreateModal();
    }
});

// ==================== EDIT MODAL ====================

async function openEditModal(userId) {
    const modal = document.getElementById('editModal');
    
    try {
        const response = await fetch(`/admin/api/user/${userId}`, {
            credentials: 'same-origin'
        });
        
        if (!response.ok) {
            try {
                const errorData = await response.json();
                showToast(errorData.message || 'Erro ao carregar dados do usuário!', 'error');
                if (response.status === 401 || response.status === 403) {
                    fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                        .finally(() => {
                            window.location.href = '/admin/login';
                        });
                    return;
                }
            } catch {
                if (response.redirected || response.status === 302) {
                    window.location.href = '/admin/login';
                    return;
                }
                showToast('Erro ao carregar dados do usuário!', 'error');
            }
            return;
        }
        
        const user = await response.json();
        document.getElementById('editUserId').value = user.id;
        preencherAvatar(document.getElementById('editAvatar'), user.name, fotoEmbaixador(user));
        document.getElementById('editName').textContent = user.name;
        document.getElementById('editCoupon').textContent = user.coupon;
        document.getElementById('editCouponInput').value = user.coupon;
        document.getElementById('editSales').value = formatCurrency(user.total_sales);
        document.getElementById('editLists').value = user.total_lists;
        document.getElementById('editGoal').value = formatCurrency(user.goal);
        
        modal.classList.add('show');
    } catch (error) {
        console.error('Erro ao carregar dados do usuário:', error);
        showToast('Erro ao carregar dados do usuário!', 'error');
    }
}

function closeEditModal() {
    const modal = document.getElementById('editModal');
    modal.classList.remove('show');
}

async function handleEditSubmit(e) {
    e.preventDefault();
    
    const userId = document.getElementById('editUserId').value;
    const couponValue = document.getElementById('editCouponInput').value.trim().toUpperCase();
    const salesValue = parseCurrency(document.getElementById('editSales').value);
    const listsValue = parseInt(document.getElementById('editLists').value) || 0;
    const goalValue = parseCurrency(document.getElementById('editGoal').value);
    
    if (!couponValue) {
        showToast('O cupom é obrigatório!', 'error');
        return;
    }
    
    const submitBtn = e.target.querySelector('.btn-primary');
    submitBtn.disabled = true;
    submitBtn.innerHTML = `
        <svg class="spin" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
        </svg>
        Salvando...
    `;
    
    try {
        const response = await fetch(`/admin/api/user/${userId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            credentials: 'same-origin',
            body: JSON.stringify({
                coupon: couponValue,
                total_sales: salesValue,
                total_lists: listsValue,
                goal: goalValue
            })
        });
        
        if (!response.ok) {
            try {
                const errorData = await response.json();
                showToast(errorData.message || 'Erro ao atualizar usuário!', 'error');
                if (response.status === 401 || response.status === 403) {
                    fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                        .finally(() => {
                            window.location.href = '/admin/login';
                        });
                    return;
                }
            } catch {
                if (response.redirected || response.status === 302) {
                    window.location.href = '/admin/login';
                    return;
                }
                showToast('Erro ao atualizar usuário!', 'error');
            }
            return;
        }
        
        const data = await response.json();
        
        if (data.success) {
            showToast(data.message, 'success');
            closeEditModal();
            refreshUsers();
        } else {
            showToast(data.message, 'error');
        }
    } catch (error) {
        showToast('Erro ao salvar alterações!', 'error');
    } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
            </svg>
            Salvar Alterações
        `;
    }
}

// ==================== HISTORY MODAL ====================

async function openHistoryModal(userId) {
    const modal = document.getElementById('historyModal');
    const tbody = document.getElementById('historyTableBody');
    const userNameEl = document.getElementById('historyUserName');
    const userCpfEl = document.getElementById('historyUserCpf');

    if (!modal || !tbody) return;

    // Preencher informações básicas do usuário a partir da linha da tabela, se disponível
    const row = document.querySelector(`tr[data-user-id="${userId}"]`);
    if (row) {
        const name = row.querySelector('.user-name')?.textContent || '';
        const cpf = row.querySelector('.user-cpf')?.textContent || '';
        if (userNameEl) userNameEl.textContent = name;
        if (userCpfEl) userCpfEl.textContent = cpf ? `CPF: ${cpf}` : '';
    }

    // Estado inicial de carregamento
    tbody.innerHTML = `
        <tr>
            <td colspan="4" class="history-loading">Carregando histórico...</td>
        </tr>
    `;

    modal.classList.add('show');

    try {
        const response = await fetch(`/admin/api/user/${userId}/history`, {
            method: 'GET',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            }
        });

        if (!response.ok) {
            try {
                const errorData = await response.json();
                showToast(errorData.message || 'Erro ao carregar histórico!', 'error');
                if (response.status === 401 || response.status === 403) {
                    fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                        .finally(() => {
                            window.location.href = '/admin/login';
                        });
                    return;
                }
            } catch {
                if (response.redirected || response.status === 302) {
                    window.location.href = '/admin/login';
                    return;
                }
                showToast('Erro ao carregar histórico!', 'error');
            }
            return;
        }

        const history = await response.json();

        if (!Array.isArray(history) || history.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6" class="history-empty">Nenhuma alteração registrada ainda.</td>
                </tr>
            `;
            return;
        }

        const rowsHtml = history.map(entry => {
            const dateStr = formatDateTime(entry.created_at);

            const deltaSales = typeof entry.delta_total_sales === 'number' ? entry.delta_total_sales : 0;
            const deltaLists = typeof entry.delta_total_lists === 'number' ? entry.delta_total_lists : 0;
            const deltaGoal = typeof entry.delta_goal === 'number' ? entry.delta_goal : 0;
            const listName = entry.list_name || '-';
            const invoiceNumber = entry.invoice_number || '-';

            const salesStr = formatSignedCurrency(deltaSales);
            const listsStr = formatSignedInteger(deltaLists);
            const goalStr = formatSignedCurrency(deltaGoal);

            return `
                <tr>
                    <td>${dateStr}</td>
                    <td>${listName}</td>
                    <td>${invoiceNumber}</td>
                    <td>${salesStr}</td>
                    <td>${listsStr}</td>
                    <td>${goalStr}</td>
                </tr>
            `;
        }).join('');

        tbody.innerHTML = rowsHtml;
    } catch (error) {
        console.error('Erro ao carregar histórico:', error);
        tbody.innerHTML = `
            <tr>
                <td colspan="6" class="history-empty">Erro ao carregar histórico. Tente novamente mais tarde.</td>
            </tr>
        `;
        showToast('Erro ao carregar histórico!', 'error');
    }
}

function closeHistoryModal() {
    const modal = document.getElementById('historyModal');
    if (modal) {
        modal.classList.remove('show');
    }
}

// ==================== DELETE MODAL ====================

function confirmDelete(userId, userName) {
    const modal = document.getElementById('deleteModal');
    document.getElementById('deleteUserId').value = userId;
    document.getElementById('deleteUserName').textContent = userName;
    modal.classList.add('show');
}

// ==================== ADD LIST MODAL ====================

function openAddListModal(userId, userName) {
    const modal = document.getElementById('addListModal');
    if (!modal) return;

    const hiddenId = document.getElementById('addListUserId');
    const avatar = document.getElementById('addListAvatar');
    const nameEl = document.getElementById('addListUserName');
    const couponEl = document.getElementById('addListUserCoupon');
    const nameInput = document.getElementById('addListName');
    const valueInput = document.getElementById('addListValue');
    const invoiceInput = document.getElementById('addListInvoiceNumber');

    if (hiddenId) hiddenId.value = userId;
    // Tentar pegar cupom (e a foto) da linha selecionada
    const row = document.querySelector(`tr[data-user-id="${userId}"]`);
    if (avatar && userName) preencherAvatar(avatar, userName, row?.querySelector('.avatar-foto img')?.getAttribute('src'));
    if (nameEl) nameEl.textContent = userName || 'Embaixador';

    const couponText = row?.querySelector('.coupon-badge')?.textContent || '';
    if (couponEl) couponEl.textContent = couponText ? `Cupom: ${couponText}` : '';

    if (nameInput) nameInput.value = '';
    if (valueInput) valueInput.value = '';
    if (invoiceInput) invoiceInput.value = '';

    modal.classList.add('show');
}

function closeAddListModal() {
    const modal = document.getElementById('addListModal');
    if (modal) {
        modal.classList.remove('show');
    }
}

async function handleAddListSubmit(e) {
    e.preventDefault();

    const userId = document.getElementById('addListUserId').value;
    const name = document.getElementById('addListName').value.trim();
    const valueStr = document.getElementById('addListValue').value;
    const invoiceNumber = document.getElementById('addListInvoiceNumber').value.trim();

    if (!name) {
        showToast('O nome da lista é obrigatório!', 'error');
        return;
    }

    const value = parseCurrency(valueStr);
    if (isNaN(value) || value <= 0) {
        showToast('Informe um valor de lista válido e maior que zero!', 'error');
        return;
    }

    const submitBtn = e.target.querySelector('.btn-primary');
    if (!submitBtn) {
        showToast('Erro ao encontrar botão de envio!', 'error');
        return;
    }

    submitBtn.disabled = true;
    submitBtn.innerHTML = `
        <svg class="spin" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
        </svg>
        Cadastrando...
    `;

    try {
        const response = await fetch(`/admin/api/user/${userId}/list`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            credentials: 'same-origin',
            body: JSON.stringify({
                name: name,
                value: value,
                invoice_number: invoiceNumber
            })
        });

        if (!response.ok) {
            try {
                const errorData = await response.json();
                showToast(errorData.message || 'Erro ao cadastrar lista!', 'error');
                if (response.status === 401 || response.status === 403) {
                    fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                        .finally(() => {
                            window.location.href = '/admin/login';
                        });
                    return;
                }
            } catch {
                if (response.redirected || response.status === 302) {
                    window.location.href = '/admin/login';
                    return;
                }
                showToast('Erro ao cadastrar lista!', 'error');
            }
            return;
        }

        const data = await response.json();
        if (data.success) {
            showToast(data.message, 'success');
            closeAddListModal();
            refreshUsers();
        } else {
            showToast(data.message || 'Erro ao cadastrar lista!', 'error');
        }
    } catch (error) {
        console.error('Erro ao cadastrar lista:', error);
        showToast('Erro ao cadastrar lista!', 'error');
    } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
            </svg>
            Cadastrar Lista
        `;
    }
}

function closeDeleteModal() {
    const modal = document.getElementById('deleteModal');
    modal.classList.remove('show');
}

async function deleteUser() {
    const userId = document.getElementById('deleteUserId').value;
    const deleteBtn = document.querySelector('#deleteModal .btn-danger');
    
    deleteBtn.disabled = true;
    deleteBtn.innerHTML = `
        <svg class="spin" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
        </svg>
        Excluindo...
    `;
    
    try {
        const response = await fetch(`/admin/api/user/${userId}`, {
            method: 'DELETE',
            credentials: 'same-origin'
        });
        
        if (!response.ok) {
            try {
                const errorData = await response.json();
                showToast(errorData.message || 'Erro ao excluir usuário!', 'error');
                if (response.status === 401 || response.status === 403) {
                    fetch('/admin/logout', { credentials: 'same-origin', method: 'GET' })
                        .finally(() => {
                            window.location.href = '/admin/login';
                        });
                    return;
                }
            } catch {
                if (response.redirected || response.status === 302) {
                    window.location.href = '/admin/login';
                    return;
                }
                showToast('Erro ao excluir usuário!', 'error');
            }
            return;
        }
        
        const data = await response.json();
        
        if (data.success) {
            showToast(data.message, 'success');
            closeDeleteModal();
            refreshUsers();
        } else {
            showToast(data.message || 'Erro ao excluir usuário!', 'error');
        }
    } catch (error) {
        console.error('Erro ao excluir usuário:', error);
        showToast('Erro ao excluir usuário!', 'error');
    } finally {
        deleteBtn.disabled = false;
        deleteBtn.innerHTML = `
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
            </svg>
            Excluir
        `;
    }
}

// ==================== UTILITY FUNCTIONS ====================

function escapeHtml(str) {
    return String(str ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// ---------- Avatar do embaixador: a foto redonda (como no app), ou a inicial quando não há foto ----------
function fotoEmbaixador(pessoa) {
    return pessoa && pessoa.foto ? `/admin/embaixadores/${pessoa.id}/foto` : null;
}

function conteudoAvatar(nome, fotoUrl) {
    return fotoUrl
        ? `<img src="${escapeHtml(fotoUrl)}" alt="" loading="lazy">`
        : escapeHtml((nome || '').trim().charAt(0).toUpperCase() || '?');
}

function avatarEmbaixador(nome, fotoUrl, classe = 'user-avatar') {
    return `<span class="${classe}${fotoUrl ? ' avatar-foto' : ''}" aria-hidden="true">${conteudoAvatar(nome, fotoUrl)}</span>`;
}

function preencherAvatar(el, nome, fotoUrl) {
    el.classList.toggle('avatar-foto', Boolean(fotoUrl));
    el.innerHTML = conteudoAvatar(nome, fotoUrl);
}

/** Minúsculas e sem acento, para a busca casar "clinico" com "Clínico" */
function normalizarBusca(texto) {
    return String(texto ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

// ---------- Paginação (tabelas de embaixadores e de campanhas) ----------
const ITENS_POR_PAGINA = 10;

/** Recorta a lista na página pedida, já corrigida para o intervalo válido */
function paginar(lista, pagina) {
    const totalPaginas = Math.max(1, Math.ceil(lista.length / ITENS_POR_PAGINA));
    const atual = Math.min(Math.max(1, pagina || 1), totalPaginas);
    const inicio = (atual - 1) * ITENS_POR_PAGINA;
    return { itens: lista.slice(inicio, inicio + ITENS_POR_PAGINA), pagina: atual, totalPaginas, total: lista.length, inicio };
}

/** Números visíveis: primeira, última, a atual e vizinhas; '…' no lugar dos saltos */
function paginasVisiveis(atual, total) {
    const numeros = [...new Set([1, atual - 1, atual, atual + 1, total])]
        .filter((n) => n >= 1 && n <= total).sort((a, b) => a - b);
    return numeros.flatMap((n, i) => (i && n - numeros[i - 1] > 1 ? ['…', n] : [n]));
}

function renderizarPaginacao(nav, pag, aoMudar) {
    if (!nav) return;
    nav.hidden = pag.total === 0;
    if (!pag.total) return;
    const fim = pag.inicio + pag.itens.length;
    const seta = (d) => `<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="${d}"/></svg>`;
    const botoes = pag.totalPaginas < 2 ? '' : `
        <div class="paginacao-botoes">
            <button type="button" class="paginacao-btn" data-pagina="${pag.pagina - 1}" ${pag.pagina === 1 ? 'disabled' : ''} aria-label="Página anterior">${seta('M15 19l-7-7 7-7')}</button>
            ${paginasVisiveis(pag.pagina, pag.totalPaginas).map((n) => n === '…'
                ? '<span class="paginacao-reticencias" aria-hidden="true">…</span>'
                : `<button type="button" class="paginacao-btn" data-pagina="${n}" ${n === pag.pagina ? 'aria-current="page"' : ''} aria-label="Página ${n}">${n}</button>`).join('')}
            <button type="button" class="paginacao-btn" data-pagina="${pag.pagina + 1}" ${pag.pagina === pag.totalPaginas ? 'disabled' : ''} aria-label="Próxima página">${seta('M9 5l7 7-7 7')}</button>
        </div>`;
    nav.innerHTML = `<p class="paginacao-resumo">Mostrando <strong>${pag.inicio + 1}–${fim}</strong> de <strong>${pag.total}</strong></p>${botoes}`;
    nav.onclick = (e) => {
        const botao = e.target.closest('[data-pagina]');
        if (!botao || botao.disabled || botao.hasAttribute('aria-current')) return;
        aoMudar(Number(botao.dataset.pagina));
        const secao = nav.closest('.table-section');
        if (secao && secao.getBoundingClientRect().top < 0) secao.scrollIntoView({ block: 'start', behavior: 'smooth' });
        const foco = nav.querySelector('[aria-current="page"]');  // o botão clicado foi recriado
        if (foco) foco.focus({ preventScroll: true });
    };
}

function formatCurrency(value) {
    return value.toLocaleString('pt-BR', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

function parseCurrency(value) {
    // Remove pontos de milhar e troca vírgula por ponto
    return parseFloat(value.replace(/\./g, '').replace(',', '.')) || 0;
}

function formatCurrencyInput(e) {
    let value = e.target.value;
    // Remove tudo exceto números e vírgula
    value = value.replace(/[^\d,]/g, '');
    e.target.value = value;
}

function formatCurrencyBlur(e) {
    let value = parseCurrency(e.target.value);
    if (!isNaN(value)) {
        e.target.value = formatCurrency(value);
    }
}

function showToast(message, type = 'success') {
    const toast = document.getElementById('toast');
    const toastMessage = toast.querySelector('.toast-message');
    const successIcon = toast.querySelector('.success-icon');
    const errorIcon = toast.querySelector('.error-icon');
    
    // Reset
    toast.classList.remove('success', 'error', 'show');
    if (successIcon) successIcon.classList.add('hidden');
    if (errorIcon) errorIcon.classList.add('hidden');
    
    // Set type
    toast.classList.add(type);
    toastMessage.textContent = message;
    
    if (type === 'success' && successIcon) {
        successIcon.classList.remove('hidden');
    } else if (type === 'error' && errorIcon) {
        errorIcon.classList.remove('hidden');
    }
    
    // Show
    toast.classList.add('show');
    
    // Hide after 3s
    setTimeout(() => {
        toast.classList.remove('show');
    }, 3000);
}

// Close modals when clicking outside
document.addEventListener('click', (e) => {
    const editModal = document.getElementById('editModal');
    const deleteModal = document.getElementById('deleteModal');
    const historyModal = document.getElementById('historyModal');
    const filterModal = document.getElementById('filterModal');
    
    if (e.target === editModal) {
        closeEditModal();
    }
    
    if (e.target === deleteModal) {
        closeDeleteModal();
    }

    if (e.target === historyModal) {
        closeHistoryModal();
    }

    if (e.target === filterModal) {
        closeFilterModal();
    }
});

// Helpers para histórico
function formatDateTime(isoString) {
    if (!isoString) return '-';
    try {
        const date = new Date(isoString);
        return date.toLocaleString('pt-BR', {
            day: '2-digit',
            month: '2-digit',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit'
        });
    } catch {
        return isoString;
    }
}

function formatSignedCurrency(value) {
    const sign = value > 0 ? '+' : value < 0 ? '-' : '';
    const absValue = Math.abs(value);
    const formatted = formatCurrency(absValue);
    const baseClass = value > 0 ? 'delta-positive' : value < 0 ? 'delta-negative' : 'delta-zero';
    const label = sign ? `${sign} R$ ${formatted}` : 'R$ 0,00';
    return `<span class="delta-value ${baseClass}">${label}</span>`;
}

function formatSignedInteger(value) {
    const sign = value > 0 ? '+' : value < 0 ? '-' : '';
    const absValue = Math.abs(value);
    const baseClass = value > 0 ? 'delta-positive' : value < 0 ? 'delta-negative' : 'delta-zero';
    const label = sign ? `${sign}${absValue}` : '0';
    return `<span class="delta-value ${baseClass}">${label}</span>`;
}

// Add spin animation for loading buttons
const style = document.createElement('style');
style.textContent = `
    .spin {
        animation: spin 1s linear infinite;
    }
    @keyframes spin {
        from { transform: rotate(0deg); }
        to { transform: rotate(360deg); }
    }
`;
document.head.appendChild(style);

