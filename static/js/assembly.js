/* ПР8: конструктор спецификаций и редактор шаблонов. */
const asmState = { card: null, version: 0, timer: null, editor: null, selection: null, saving: null, ready: false, templates: [] };
const ASM_ADMIN = document.body.dataset.role === 'admin';
const asmEscape = value => escapeHtml(value).replace(/"/g, '&quot;').replace(/'/g, '&#39;');

async function loadAssembly(preferredId = null) {
    const version = ++asmState.version;
    asmState.selection = null;
    asmState.card = null;
    clearTimeout(asmState.timer);
    showLoading();
    const loading = document.querySelector('#content > .loading-state');
    try {
        const list = await apiRequest('/assembly/templates');
        if (version !== asmState.version || !loading.isConnected) return;
        asmState.templates = list;
        document.getElementById('content').innerHTML = `
            <div class="page-header"><h1><i class="fas fa-puzzle-piece"></i> Конструктор сборок</h1>
            <p class="subtitle">Подберите компоненты LEGO — совместимость проверяется при каждом изменении</p></div>
            <div class="card-panel mb-3 overflow-visible"><div class="card-panel-body d-flex gap-2 flex-wrap align-items-center">
                <label for="asmTemplate">Шаблон сборки</label>
                <select id="asmTemplate" class="form-select w-auto" onchange="asmSelect(Number(this.value))">
                <option value="">Выберите шаблон</option>${list.map(t => `<option value="${t.id}">${asmEscape(t.наименование)}</option>`).join('')}</select>
                ${ASM_ADMIN ? courseworkActionMenu('Шаблон', `
                    <button type="button" class="dropdown-item" onclick="asmEdit()">Новый шаблон</button>
                    <button type="button" id="asmEditCurrent" class="dropdown-item" onclick="asmEdit(asmState.card)" disabled>Редактировать выбранный</button>`) : ''}
            </div></div><div id="asmBody">${list.length ? '' : '<div class="alert alert-info">Шаблоны ещё не добавлены. Загрузите демонстрационные данные ПР8 или создайте шаблон в режиме администратора.</div>'}</div>`;
        if (list.length) {
            const id = list.some(t => t.id === preferredId) ? preferredId : list[0].id;
            document.getElementById('asmTemplate').value = id;
            await asmSelect(id);
        }
    } catch (e) {
        if (version === asmState.version && loading.isConnected) showError(e.message);
    }
}

function asmParameterInput(p) {
    const value = p.по_умолчанию ?? '';
    const common = `id="asmParam${p.id}" class="form-control asm-param" data-pid="${p.id}" data-type="${p.тип}" oninput="asmSchedule()"`;
    const input = p.тип === 'ENUM'
        ? `<select ${common}><option value="">— выберите —</option>${p.значения.map(v => `<option value="${v.id}" ${String(value) === String(v.id) ? 'selected' : ''}>${asmEscape(v.value)}</option>`).join('')}</select>`
        : `<input ${common} type="${p.тип === 'STRING' ? 'text' : 'number'}" step="${p.тип === 'INTEGER' ? 1 : 'any'}" value="${asmEscape(value)}" ${p.мин != null ? `min="${p.мин}"` : ''} ${p.макс != null ? `max="${p.макс}"` : ''}>`;
    return `<div class="col-md-6"><label class="form-label" for="asmParam${p.id}">${asmEscape(p.полное_имя)}${p.обязательный ? ' *' : ''}${p.ед_изм ? ', ' + asmEscape(p.ед_изм) : ''}</label>${input}
        <small class="text-muted">${asmEscape(p.обозначение)}${p.мин != null || p.макс != null ? `; диапазон ${p.мин ?? '…'} — ${p.макс ?? '…'}` : ''}</small></div>`;
}

async function asmSelect(id) {
    const version = ++asmState.version;
    clearTimeout(asmState.timer);
    asmState.card = null;
    asmState.selection = null;
    asmState.ready = false;
    const body = document.getElementById('asmBody');
    const edit = document.getElementById('asmEditCurrent');
    if (edit) edit.disabled = true;
    body.innerHTML = '';
    if (!id) return;
    try {
        const [card, orders] = await Promise.all([apiRequest(`/assembly/templates/${id}`), apiRequest('/cfg/orders')]);
        const libraries = await Promise.all(card.места.map(s => apiRequest(`/assembly/templates/${id}/components/${encodeURIComponent(s.код)}`)));
        if (version !== asmState.version || !body.isConnected) return;
        asmState.card = card;
        asmState.selection = { card, libraries, filterMetadata: null };
        if (edit) edit.disabled = false;
        const groups = new Map();
        for (const p of card.параметры) {
            const name = p.группа || 'Параметры сборки';
            if (!groups.has(name)) groups.set(name, []);
            groups.get(name).push(p);
        }
        body.innerHTML = `
            <div class="row g-3"><div class="col-xl-6"><div class="card-panel"><div class="card-panel-body">
            <h2 class="h5">${asmEscape(card.изделие.наименование)}</h2>${card.описание ? `<p>${asmEscape(card.описание)}</p>` : ''}
            ${card.правила.length ? `<details class="small mb-3"><summary>Правила шаблона</summary>
                <ul class="mt-2 mb-0">${card.правила.map(rule => `<li><b>${asmEscape(rule.наименование)}</b>${rule.активно ? '' : ' (отключено)'}
                    <code>${asmEscape(rule.выражение)}</code><div>${asmEscape(rule.сообщение)}${rule.рекомендация ? ' ' + asmEscape(rule.рекомендация) : ''}</div></li>`).join('')}</ul></details>` : ''}
            ${[...groups].map(([name, params]) => `<h3 class="h6 mt-3">${asmEscape(name)}</h3><div class="row g-2">${params.map(asmParameterInput).join('')}</div>`).join('')}
            <h3 class="h6 mt-4">Компоненты</h3>${card.места.map((s, i) => `<div class="mb-3">
                <label class="form-label" for="asmSlot${s.id}"><b>${asmEscape(s.наименование)}</b> · ${s.количество} шт. ${s.обязательное ? '(обязательно)' : '(опция)'}</label>
                <input type="search" class="form-control form-control-sm mb-1" aria-label="Поиск: ${asmEscape(s.наименование)}" placeholder="Поиск по названию или артикулу" data-asm-query="${s.id}" oninput="asmFilter(${s.id}, this.value)">
                <select id="asmSlot${s.id}" class="form-select asm-slot" data-code="${asmEscape(s.код)}" onchange="asmSchedule()"><option value="">— не выбран —</option>
                ${libraries[i].map(p => asmComponentOption(p, s.по_умолчанию_id)).join('')}</select>
                ${libraries[i].some(p => Object.keys(p.значения).length) ? `<details class="small mt-1" ontoggle="if (this.open) asmLoadFilters(this, ${i})">
                    <summary>Отбор по параметрам</summary><div class="mt-2"></div>
                </details>` : ''}</div>`).join('')}
            <div class="row g-2"><div class="col-sm-4"><label for="asmQty">Количество сборок</label><input id="asmQty" class="form-control" type="number" min="1" step="any" value="1" oninput="asmSchedule()"></div>
            <div class="col-sm-8"><label for="asmOrder">Добавить в заказ</label><select id="asmOrder" class="form-select" onchange="asmUpdateSave()"><option value="">Сохранить без заказа</option>${orders.filter(o => o.статус === 'ЧЕРНОВИК').map(o => `<option value="${o.id}">${asmEscape(o.номер)} · ${asmEscape(o.заказчик)}</option>`).join('')}</select></div></div>
            <label class="form-label mt-3" for="asmName">Название готовой сборки</label><input id="asmName" class="form-control" maxlength="200" placeholder="Можно оставить пустым" oninput="asmUpdateSave()">
            <button id="asmSave" class="btn btn-primary mt-3" disabled onclick="asmSave()">Сохранить сборку</button><div id="asmSaved" class="mt-2"></div>
            </div></div></div><div class="col-xl-6"><div class="card-panel"><div class="card-panel-body"><h2 class="h5">Проверка совместимости</h2><div id="asmCheck" aria-live="polite"></div></div></div></div></div>
            <div class="card-panel mt-3"><div class="card-panel-body"><h2 class="h5">Спецификация и ведомость материалов</h2><div id="asmSpec"></div></div></div>`;
        await asmCheck();
    } catch (e) { if (version === asmState.version && body.isConnected) showError(e.message, 'asmBody'); }
}

function asmComponentOption(product, selectedId) {
    return `<option value="${product.id}" ${product.id === selectedId ? 'selected' : ''}>${asmEscape(product.наименование)} · ${asmEscape(product.артикул || '')} · ${bomNum(product.цена, 2)} руб.</option>`;
}

async function asmLoadFilters(details, index) {
    const box = details.lastElementChild;
    if (box.dataset.loaded) return;
    const selection = asmState.selection;
    box.dataset.loaded = 'true';
    box.textContent = 'Загрузка параметров…';
    try {
        if (!selection.filterMetadata) {
            const ids = new Set(selection.libraries.flatMap(library => library.flatMap(p => Object.keys(p.значения))));
            selection.filterMetadata = apiRequest('/parameters').then(async definitions => {
                const params = definitions.filter(p => ids.has(String(p.id)));
                const enums = [...new Set(params.filter(p => p.перечисление_id).map(p => p.перечисление_id))];
                const values = await Promise.all(enums.map(id => apiRequest(`/enumerations/${id}/values`)));
                return { params, labels: new Map(values.flat().map(v => [v.id, v.value])) };
            });
        }
        const { params, labels } = await selection.filterMetadata;
        if (!details.isConnected || asmState.selection !== selection) return;
        const library = selection.libraries[index];
        const fields = params.map(p => {
            const values = [...new Set(library.map(component => component.значения[p.id]).filter(value => value != null))];
            if (!values.length) return '';
            const id = `asmFilter${index}-${p.id}`;
            return `<div class="col-sm-6">
                <label for="${id}" class="form-label">${asmEscape(p.полное_имя)}${p.единица_измерения ? ', ' + asmEscape(p.единица_измерения) : ''}</label>
                <select id="${id}" class="form-select form-select-sm" data-param="${p.id}">
                    <option value="">Любое значение</option>
                    ${values.sort((a, b) => typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'ru'))
                        .map(value => `<option value="${asmEscape(JSON.stringify(value))}">${asmEscape(p.тип_параметра === 'ENUM' ? labels.get(value) ?? value : value)}</option>`).join('')}
                </select>
            </div>`;
        }).join('');
        box.innerHTML = fields ? `<form onsubmit="event.preventDefault(); asmSearchComponents(this, ${index})">
            <div class="row g-2">${fields}</div>
            <button type="submit" class="btn btn-sm btn-outline-primary mt-2">Применить отбор</button>
            <button type="reset" class="btn btn-sm btn-link mt-2" onclick="asmSearchComponents(this.form, ${index}, true)">Сбросить отбор</button>
            <div class="mt-1" role="status"></div>
        </form>` : 'У компонентов этого места нет параметров для отбора.';
    } catch (e) {
        selection.filterMetadata = null;
        delete box.dataset.loaded;
        box.textContent = `${e.message}. Сверните и снова откройте отбор, чтобы повторить.`;
    }
}

async function asmSearchComponents(form, index, reset = false) {
    const selection = asmState.selection;
    const slot = selection.card.места[index];
    const select = document.getElementById(`asmSlot${slot.id}`);
    const query = document.querySelector(`[data-asm-query="${slot.id}"]`);
    const parameters = {};
    if (!reset) {
        for (const field of form.querySelectorAll('[data-param]')) {
            if (field.value) parameters[field.dataset.param] = JSON.parse(field.value);
        }
    }
    const status = form.querySelector('[role="status"]');
    const request = String(Number(form.dataset.request || 0) + 1);
    form.dataset.request = request;
    status.textContent = 'Поиск…';
    try {
        const path = `/assembly/templates/${selection.card.id}/components/${encodeURIComponent(slot.код)}`;
        const results = reset ? selection.libraries[index] : await apiRequest(path + '/search', 'POST', {
            параметры: parameters
        });
        if (!select.isConnected || form.dataset.request !== request) return;
        const selectedId = Number(select.value);
        const selected = selection.libraries[index].find(p => p.id === selectedId);
        const kept = selected && !results.some(p => p.id === selectedId);
        select.innerHTML = '<option value="">— не выбран —</option>' +
            (kept ? asmComponentOption(selected, selectedId) : '') +
            results.map(p => asmComponentOption(p, selectedId)).join('');
        asmFilter(slot.id, query.value);
        status.textContent = `Найдено: ${results.length}.${kept ? ' Текущий компонент сохранён вне результатов отбора.' : ''}`;
    } catch (e) {
        if (form.isConnected && form.dataset.request === request) status.textContent = e.message;
    }
}

function asmFilter(id, query) {
    const select = document.getElementById(`asmSlot${id}`);
    for (const option of select.options) option.hidden = Boolean(option.value) && !option.selected && !option.textContent.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase());
}

function asmRead() {
    const body = { выбор: {}, значения: {}, количество: Number(document.getElementById('asmQty').value), частичная: true };
    document.querySelectorAll('.asm-slot').forEach(el => { body.выбор[el.dataset.code] = el.value ? Number(el.value) : null; });
    document.querySelectorAll('.asm-param').forEach(el => {
        body.значения[el.dataset.pid] = el.value === '' ? null : el.dataset.type === 'STRING' ? el.value : Number(el.value);
    });
    return body;
}

function asmSchedule() {
    clearTimeout(asmState.timer);
    ++asmState.version;
    asmState.ready = false;
    asmUpdateSave();
    asmState.timer = setTimeout(asmCheck, 250);
}

async function asmCheck() {
    const version = ++asmState.version;
    if (!asmState.card || !document.getElementById('asmCheck')) return;
    const id = asmState.card.id;
    document.getElementById('asmCheck').textContent = 'Проверяем выбранные компоненты…';
    document.getElementById('asmSpec').innerHTML = '';
    try {
        const body = asmRead();
        const report = await apiRequest(`/assembly/templates/${id}/check`, 'POST', body);
        if (version !== asmState.version || !document.getElementById('asmCheck')) return;
        document.getElementById('asmCheck').innerHTML = `<div class="alert ${report.готово ? 'alert-success' : report.допустимо ? 'alert-warning' : 'alert-danger'}">${report.готово ? 'Компоненты совместимы. Сборку можно сохранить.' : report.допустимо ? 'Выберите все обязательные компоненты.' : 'Сборка содержит ошибки.'}</div>
            ${report.ошибки.map(e => `<div class="text-danger mb-2">${asmEscape(e)}</div>`).join('')}
            ${report.проверки.map(r => `<div class="border-bottom py-2"><b>${asmEscape(r.наименование)}</b> <span class="badge ${r.статус === 'ВЫПОЛНЕНО' ? 'bg-success' : ['ОЖИДАНИЕ', 'ПРОПУЩЕНО'].includes(r.статус) ? 'bg-secondary' : 'bg-danger'}">${r.статус}</span>
            ${r.выражение ? `<div class="small"><code>${asmEscape(r.выражение)}</code></div>` : ''}
            ${r.значения ? `<div class="small text-muted">${Object.entries(r.значения).map(([k, v]) => `${asmEscape(k)} = ${asmEscape(v)}`).join('; ')}</div>` : ''}
            ${['НАРУШЕНО', 'ОШИБКА'].includes(r.статус) ? `<div class="text-danger">${asmEscape(r.сообщение)}</div><div class="small">${asmEscape(r.рекомендация || '')}</div>
            <div class="small">${(r.компоненты || []).map(c => asmEscape(c.изделие || c)).join(' ↔ ')}</div>` : ''}</div>`).join('')}`;
        if (report.готово) {
            const spec = await apiRequest(`/assembly/templates/${id}/specification`, 'POST', body);
            if (version !== asmState.version || !document.getElementById('asmSpec')) return;
            asmState.ready = spec.готово;
            asmUpdateSave();
            document.getElementById('asmSpec').innerHTML = asmSpecHtml(spec);
        }
    } catch (e) {
        if (version === asmState.version && document.getElementById('asmCheck')) showError(e.message, 'asmCheck');
    }
}

function asmSpecHtml(spec) {
    function tree(node) {
        return `<li>${node.место ? `<span class="text-muted">${asmEscape(node.место)}: </span>` : ''}${asmEscape(node.наименование)} — ${node.количество} ${asmEscape(node.ед_изм || 'шт')}${node.children.length ? `<ul>${node.children.map(tree).join('')}</ul>` : ''}</li>`;
    }
    return spec.готово ? `<div class="row"><div class="col-lg-6"><h3 class="h6">Иерархический состав</h3><ul>${tree(spec.дерево)}</ul></div>
        <div class="col-lg-6"><h3 class="h6">Конечные компоненты и материалы</h3><table class="table table-sm"><thead><tr><th>Компонент</th><th>На сборку</th><th>Всего</th><th>Ед.</th></tr></thead><tbody>
        ${spec.ведомость.map(r => `<tr><td>${asmEscape(r.наименование)}</td><td>${r.норма_на_единицу}</td><td>${r.количество}</td><td>${asmEscape(r.ед_изм)}</td></tr>`).join('')}</tbody></table>
        <p>Цена сборки: <b>${spec.цена.toFixed(2)} руб.</b>; стоимость: <b>${spec.стоимость.toFixed(2)} руб.</b></p></div></div>` : 'Спецификация появится после успешной проверки.';
}

async function asmSave() {
    const button = document.getElementById('asmSave');
    if (button.disabled) return;
    const selection = asmState.selection;
    const body = asmSaveBody();
    asmState.saving = selection;
    asmUpdateSave();
    try {
        const result = await apiRequest(`/assembly/templates/${selection.card.id}/configurations`, 'POST', body);
        selection.saved = JSON.stringify(body);
        if (!button.isConnected) return;
        document.getElementById('asmSaved').innerHTML = `<div class="alert alert-success">Сборка №${result.изделие_id} сохранена${result.позиция_заказа_id ? ' и добавлена в заказ' : ''}.
            <button type="button" class="btn btn-sm btn-link" onclick="asmShowConfiguration(${result.изделие_id})">Открыть сборку</button>
            <button type="button" class="btn btn-sm btn-link" onclick="bomOpenProduct(${result.изделие_id})">Открыть спецификацию</button></div>`;
        showToast('Сборка сохранена');
    } catch (e) { showToast(e.message, 'error'); }
    finally {
        if (asmState.saving === selection) asmState.saving = null;
        if (button.isConnected) asmUpdateSave();
    }
}

function asmSaveBody() {
    return {
        ...asmRead(), частичная: false,
        заказ_id: Number(document.getElementById('asmOrder').value) || null,
        наименование: document.getElementById('asmName').value.trim() || null
    };
}

function asmUpdateSave() {
    const button = document.getElementById('asmSave');
    if (button) button.disabled = !asmState.ready || asmState.saving === asmState.selection ||
        asmState.selection.saved === JSON.stringify(asmSaveBody());
}

async function asmShowConfiguration(productId) {
    const modal = bomModal('Сохранённая сборка', '<div data-assembly-snapshot role="status">Загрузка…</div>', '', 'modal-xl');
    const out = modal.querySelector('[data-assembly-snapshot]');
    try {
        const { снимок: snapshot, изделие: product, параметры: parameters } = await apiRequest(`/assembly/configurations/${productId}`);
        const params = new Map(parameters.map(p => [String(p.id), p]));
        out.innerHTML = `<h3 class="h5">${asmEscape(product.наименование)}</h3>
            <details open class="mb-3"><summary>Параметры и результаты проверки</summary>
            ${Object.entries(snapshot.значения).map(([id, value]) => {
                const p = params.get(id);
                const display = p?.значения.find(v => v.id === value)?.value ?? value;
                return `<div>${asmEscape(p?.полное_имя ?? 'Параметр №' + id)}: <b>${asmEscape(display)}</b></div>`;
            }).join('')}
            <ul class="mt-2 mb-0">${snapshot.проверки.map(r => `<li>${asmEscape(r.наименование)} — ${asmEscape(r.статус)}${r.выражение ? ` <code>${asmEscape(r.выражение)}</code>` : ''}</li>`).join('')}</ul></details>
            ${asmSpecHtml(snapshot)}`;
    } catch (e) { out.textContent = e.message; }
}

/* Редактор конструктора: обычные поля для мест и правил. */
async function asmEdit(card = null) {
    try {
        if (document.getElementById('asmEditor')) return;
        const [products, classes] = await Promise.all([apiRequest('/cfg/products'), apiRequest('/categories')]);
        if (document.getElementById('asmEditor')) return;
        const used = new Set(asmState.templates.map(t => t.изделие_id));
        const available = products.filter(p => p.id === card?.изделие.id ||
            (p.вид_конфигурации === 'ТИПОВОЕ' && !used.has(p.id)));
        if (!available.length) {
            showToast('Нет свободных типовых изделий. Сделайте изделие типовым в разделе «Типовые изделия».', 'error');
            return;
        }
        asmState.editor = { id: card?.id, products, classes, места: card ? structuredClone(card.места) : [], правила: card ? structuredClone(card.правила) : [] };
        const dialog = document.createElement('dialog');
        dialog.id = 'asmEditor';
        dialog.style.cssText = 'width:min(1100px,95vw);max-height:90vh;border:0;border-radius:12px;padding:24px;overflow:auto';
        dialog.innerHTML = `<h2 class="h4">${card ? 'Редактирование' : 'Новый шаблон'} сборки</h2>
            <label for="asmEditProduct">Типовое изделие</label><select id="asmEditProduct" class="form-select" ${card ? 'disabled' : ''}>${available.map(p => `<option value="${p.id}" ${p.id === card?.изделие.id ? 'selected' : ''}>${asmEscape(p.наименование)}</option>`).join('')}</select>
            <label for="asmEditDescription" class="mt-2">Описание</label><textarea id="asmEditDescription" class="form-control">${asmEscape(card?.описание || '')}</textarea>
            <h3 class="h5 mt-3">Места компонентов</h3><p class="small">Код используется в формулах. Компоненты выбираются из указанного класса и его потомков.</p><div id="asmEditSlots"></div><button class="btn btn-sm btn-outline-primary" onclick="asmAddSlot()">Добавить место</button>
            <h3 class="h5 mt-3">Правила совместимости</h3><p class="small">Ссылки: код_места.обозначение_параметра или изделие.обозначение_параметра. Доступны арифметика, AND, OR, IN и функции ПР7.</p><div id="asmEditRules"></div><button class="btn btn-sm btn-outline-primary" onclick="asmAddRule()">Добавить правило</button>
            <div id="asmEditError" class="text-danger my-2" role="alert"></div><div class="d-flex gap-2 mt-3 flex-wrap"><button class="btn btn-primary" onclick="asmSaveTemplate(this)">Сохранить шаблон</button><button class="btn btn-secondary" onclick="document.getElementById('asmEditor').close()">Закрыть</button>${card ? '<button class="btn btn-outline-danger ms-auto" onclick="asmDeleteTemplate(this)">Удалить шаблон</button>' : ''}</div>`;
        dialog.addEventListener('close', () => dialog.remove());
        document.body.appendChild(dialog);
        asmDrawSlots(); asmDrawRules(); dialog.showModal();
    } catch (e) { showToast(e.message, 'error'); }
}

function asmAddSlot() {
    asmCaptureEditor();
    asmState.editor.места.push({ код: '', наименование: '', класс_id: asmState.editor.classes[0]?.id, количество: 1, обязательное: true, по_умолчанию_id: null });
    asmDrawSlots();
}
function asmAddRule() {
    asmCaptureEditor();
    asmState.editor.правила.push({ наименование: '', выражение: '', сообщение: '', рекомендация: '', активно: true });
    asmDrawRules();
}
function asmRemoveRow(type, index) {
    asmCaptureEditor(); asmState.editor[type].splice(index, 1);
    if (type === 'места') asmDrawSlots(); else asmDrawRules();
}
function asmDrawSlots() {
    document.getElementById('asmEditSlots').innerHTML = asmState.editor.места.map((s, i) => `<div class="border rounded p-2 mb-2 asm-edit-slot"><div class="row g-2">
        <div class="col-md-3"><label>Код</label><input class="form-control" data-field="код" value="${asmEscape(s.код)}"></div>
        <div class="col-md-4"><label>Наименование</label><input class="form-control" data-field="наименование" value="${asmEscape(s.наименование)}"></div>
        <div class="col-md-5"><label>Класс</label><select class="form-select" data-field="класс_id" onchange="asmUpdateSlotDefaults(this)">${asmState.editor.classes.map(c => `<option value="${c.id}" ${c.id === s.класс_id ? 'selected' : ''}>${asmEscape(c.название || c.name)}</option>`).join('')}</select></div>
        <div class="col-md-3"><label>Количество</label><input class="form-control" data-field="количество" type="number" min="0.001" step="any" value="${s.количество}"></div>
        <div class="col-md-6"><label>Компонент по умолчанию</label><select class="form-select" data-field="по_умолчанию_id">${asmDefaultOptions(s.класс_id, s.по_умолчанию_id)}</select></div>
        <div class="col-md-3 pt-4"><label><input data-field="обязательное" type="checkbox" ${s.обязательное ? 'checked' : ''}> Обязательно</label><button class="btn btn-sm text-danger" onclick="asmRemoveRow('места',${i})">Убрать</button></div></div></div>`).join('');
}
function asmDefaultOptions(classId, selectedId) {
    const { classes, products } = asmState.editor;
    const parents = new Map(classes.map(c => [c.id, c.parent_id]));
    const eligible = new Set([classId]);
    for (const id of parents.keys()) {
        const path = new Set();
        let cursor = id;
        while (cursor != null && !eligible.has(cursor) && !path.has(cursor)) {
            path.add(cursor);
            cursor = parents.get(cursor);
        }
        if (eligible.has(cursor)) path.forEach(child => eligible.add(child));
    }
    return '<option value="">Не выбирать</option>' +
        products.filter(p => p.вид_конфигурации !== 'ТИПОВОЕ' && eligible.has(p.класс_id))
            .map(p => `<option value="${p.id}" ${p.id === selectedId ? 'selected' : ''}>${asmEscape(p.наименование)}</option>`).join('');
}

function asmUpdateSlotDefaults(field) {
    const select = field.closest('.asm-edit-slot').querySelector('[data-field="по_умолчанию_id"]');
    select.innerHTML = asmDefaultOptions(Number(field.value), Number(select.value));
}

function asmDrawRules() {
    document.getElementById('asmEditRules').innerHTML = asmState.editor.правила.map((r, i) => `<div class="border rounded p-2 mb-2 asm-edit-rule">
        ${[['наименование', 'Название'], ['выражение', 'Формула'], ['сообщение', 'Сообщение при нарушении'], ['рекомендация', 'Рекомендация']].map(([key, label]) => `<label class="small">${label}</label><input class="form-control mb-1" data-field="${key}" value="${asmEscape(r[key] || '')}">`).join('')}
        <label><input data-field="активно" type="checkbox" ${r.активно ? 'checked' : ''}> Активно</label><button class="btn btn-sm text-danger" onclick="asmRemoveRow('правила',${i})">Убрать</button></div>`).join('');
}
function asmCaptureEditor() {
    for (const [selector, type] of [['.asm-edit-slot', 'места'], ['.asm-edit-rule', 'правила']]) {
        asmState.editor[type] = [...document.querySelectorAll(selector)].map(row => Object.fromEntries([...row.querySelectorAll('[data-field]')].map(el => {
            const key = el.dataset.field;
            const value = el.type === 'checkbox' ? el.checked : ['класс_id', 'количество', 'по_умолчанию_id'].includes(key) ? (el.value ? Number(el.value) : null) : el.value;
            return [key, value];
        })));
    }
}
async function asmSaveTemplate(button) {
    button.disabled = true;
    const dialog = button.closest('dialog');
    asmCaptureEditor();
    const editor = asmState.editor;
    try {
        const saved = await apiRequest('/assembly/templates' + (editor.id ? '/' + editor.id : ''), editor.id ? 'PUT' : 'POST', {
            изделие_id: Number(document.getElementById('asmEditProduct').value), описание: document.getElementById('asmEditDescription').value,
            места: editor.места, правила: editor.правила
        });
        dialog.close();
        showToast('Шаблон сохранён');
        if (document.getElementById('asmTemplate')) await loadAssembly(saved.id);
    } catch (e) {
        dialog.querySelector('#asmEditError').textContent = e.message;
        button.disabled = false;
    }
}
async function asmDeleteTemplate(button) {
    if (!confirm('Удалить выбранный шаблон сборки?')) return;
    button.disabled = true;
    const dialog = button.closest('dialog');
    try {
        await apiRequest(`/assembly/templates/${asmState.editor.id}`, 'DELETE');
        dialog.close();
        if (document.getElementById('asmTemplate')) await loadAssembly();
    } catch (e) {
        dialog.querySelector('#asmEditError').textContent = e.message;
        button.disabled = false;
    }
}
