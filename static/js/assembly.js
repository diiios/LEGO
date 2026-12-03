/* ПР8: конструктор спецификаций и редактор шаблонов. */
const asmState = { card: null, version: 0, timer: null, editor: null };
const ASM_ADMIN = document.body.dataset.role === 'admin';
const asmEscape = value => escapeHtml(value).replace(/"/g, '&quot;').replace(/'/g, '&#39;');

async function loadAssembly() {
    ++asmState.version;
    clearTimeout(asmState.timer);
    showLoading();
    try {
        const list = await apiRequest('/assembly/templates');
        document.getElementById('content').innerHTML = `
            <div class="page-header"><h1><i class="fas fa-puzzle-piece"></i> Конструктор сборок</h1>
            <p class="subtitle">Подберите компоненты LEGO — совместимость проверяется при каждом изменении</p></div>
            <div class="card-panel mb-3"><div class="card-panel-body d-flex gap-2 flex-wrap align-items-center">
                <label for="asmTemplate">Шаблон сборки</label>
                <select id="asmTemplate" class="form-select w-auto" onchange="asmSelect(Number(this.value))">
                <option value="">Выберите шаблон</option>${list.map(t => `<option value="${t.id}">${asmEscape(t.наименование)}</option>`).join('')}</select>
                ${ASM_ADMIN ? '<button class="btn btn-outline-primary" onclick="asmEdit()">Новый шаблон</button><button class="btn btn-outline-secondary" onclick="asmEdit(asmState.card)">Редактировать</button>' : ''}
            </div></div><div id="asmBody">${list.length ? '' : '<div class="alert alert-info">Шаблоны ещё не добавлены. Загрузите демонстрационные данные ПР8 или создайте шаблон в режиме администратора.</div>'}</div>`;
        if (list.length) {
            document.getElementById('asmTemplate').value = list[0].id;
            await asmSelect(list[0].id);
        }
    } catch (e) { showError(e.message); }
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
    if (!id) { document.getElementById('asmBody').innerHTML = ''; return; }
    try {
        const [card, orders] = await Promise.all([apiRequest(`/assembly/templates/${id}`), apiRequest('/cfg/orders')]);
        const libraries = await Promise.all(card.места.map(s => apiRequest(`/assembly/templates/${id}/components/${encodeURIComponent(s.код)}`)));
        if (version !== asmState.version || !document.getElementById('asmBody')) return;
        asmState.card = card;
        const groups = {};
        card.параметры.forEach(p => (groups[p.группа || 'Параметры сборки'] ||= []).push(p));
        document.getElementById('asmBody').innerHTML = `
            <div class="row g-3"><div class="col-xl-6"><div class="card-panel"><div class="card-panel-body">
            <h2 class="h5">${asmEscape(card.изделие.наименование)}</h2><p>${asmEscape(card.описание || '')}</p>
            ${Object.entries(groups).map(([name, params]) => `<h3 class="h6 mt-3">${asmEscape(name)}</h3><div class="row g-2">${params.map(asmParameterInput).join('')}</div>`).join('')}
            <h3 class="h6 mt-4">Компоненты</h3>${card.места.map((s, i) => `<div class="mb-3">
                <label class="form-label" for="asmSlot${s.id}"><b>${asmEscape(s.наименование)}</b> · ${s.количество} шт. ${s.обязательное ? '(обязательно)' : '(опция)'}</label>
                <input type="search" class="form-control form-control-sm mb-1" aria-label="Поиск: ${asmEscape(s.наименование)}" placeholder="Поиск по названию или артикулу" oninput="asmFilter(${s.id}, this.value)">
                <select id="asmSlot${s.id}" class="form-select asm-slot" data-code="${asmEscape(s.код)}" onchange="asmSchedule()"><option value="">— не выбран —</option>
                ${libraries[i].map(p => `<option value="${p.id}" ${p.id === s.по_умолчанию_id ? 'selected' : ''}>${asmEscape(p.наименование)} · ${asmEscape(p.артикул || '')} · ${p.цена} руб.</option>`).join('')}</select></div>`).join('')}
            <div class="row g-2"><div class="col-sm-4"><label for="asmQty">Количество сборок</label><input id="asmQty" class="form-control" type="number" min="1" step="any" value="1" oninput="asmSchedule()"></div>
            <div class="col-sm-8"><label for="asmOrder">Добавить в заказ</label><select id="asmOrder" class="form-select"><option value="">Сохранить без заказа</option>${orders.filter(o => o.статус === 'ЧЕРНОВИК').map(o => `<option value="${o.id}">${asmEscape(o.номер)} · ${asmEscape(o.заказчик)}</option>`).join('')}</select></div></div>
            <label class="form-label mt-3" for="asmName">Название готовой сборки</label><input id="asmName" class="form-control" maxlength="200" placeholder="Можно оставить пустым">
            <button id="asmSave" class="btn btn-primary mt-3" disabled onclick="asmSave()">Сохранить сборку</button><div id="asmSaved" class="mt-2"></div>
            </div></div></div><div class="col-xl-6"><div class="card-panel"><div class="card-panel-body"><h2 class="h5">Проверка совместимости</h2><div id="asmCheck" aria-live="polite"></div></div></div></div></div>
            <div class="card-panel mt-3"><div class="card-panel-body"><h2 class="h5">Спецификация и ведомость материалов</h2><div id="asmSpec"></div></div></div>`;
        await asmCheck();
    } catch (e) { if (version === asmState.version) showError(e.message, 'asmBody'); }
}

function asmFilter(id, query) {
    const select = document.getElementById(`asmSlot${id}`);
    for (const option of select.options) option.hidden = Boolean(option.value) && !option.textContent.toLocaleLowerCase().includes(query.toLocaleLowerCase());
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
    const button = document.getElementById('asmSave');
    if (button) button.disabled = true;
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
            document.getElementById('asmSave').disabled = !spec.готово;
            asmRenderSpec(spec);
        }
    } catch (e) {
        if (version === asmState.version && document.getElementById('asmCheck')) showError(e.message, 'asmCheck');
    }
}

function asmRenderSpec(spec) {
    function tree(node) {
        return `<li>${asmEscape(node.наименование)} — ${node.количество} ${asmEscape(node.ед_изм || 'шт')}${node.children.length ? `<ul>${node.children.map(tree).join('')}</ul>` : ''}</li>`;
    }
    document.getElementById('asmSpec').innerHTML = spec.готово ? `<div class="row"><div class="col-lg-6"><h3 class="h6">Иерархический состав</h3><ul>${tree(spec.дерево)}</ul></div>
        <div class="col-lg-6"><h3 class="h6">Конечные компоненты и материалы</h3><table class="table table-sm"><thead><tr><th>Компонент</th><th>На сборку</th><th>Всего</th><th>Ед.</th></tr></thead><tbody>
        ${spec.ведомость.map(r => `<tr><td>${asmEscape(r.наименование)}</td><td>${r.норма_на_единицу}</td><td>${r.количество}</td><td>${asmEscape(r.ед_изм)}</td></tr>`).join('')}</tbody></table>
        <p>Цена сборки: <b>${spec.цена.toFixed(2)} руб.</b>; стоимость: <b>${spec.стоимость.toFixed(2)} руб.</b></p></div></div>` : 'Спецификация появится после успешной проверки.';
}

async function asmSave() {
    const button = document.getElementById('asmSave');
    button.disabled = true;
    try {
        const body = asmRead();
        body.частичная = false;
        body.заказ_id = Number(document.getElementById('asmOrder').value) || null;
        body.наименование = document.getElementById('asmName').value.trim() || null;
        const result = await apiRequest(`/assembly/templates/${asmState.card.id}/configurations`, 'POST', body);
        document.getElementById('asmSaved').innerHTML = `<div class="alert alert-success">Сборка №${result.изделие_id} сохранена${result.позиция_заказа_id ? ' и добавлена в заказ' : ''}. Состав доступен в разделе BOM.</div>`;
        showToast('Сборка сохранена');
    } catch (e) { showToast(e.message, 'error'); }
    finally { if (button.isConnected) button.disabled = false; }
}

/* Редактор конструктора: обычные поля для мест и правил. */
async function asmEdit(card = null) {
    try {
        const [products, classes] = await Promise.all([apiRequest('/cfg/products'), apiRequest('/categories')]);
        asmState.editor = { id: card?.id, products, classes, места: card ? structuredClone(card.места) : [], правила: card ? structuredClone(card.правила) : [] };
        const dialog = document.createElement('dialog');
        dialog.id = 'asmEditor';
        dialog.style.cssText = 'width:min(1100px,95vw);max-height:90vh;border:0;border-radius:12px;padding:24px;overflow:auto';
        dialog.innerHTML = `<h2 class="h4">${card ? 'Редактирование' : 'Новый шаблон'} сборки</h2>
            <label for="asmEditProduct">Типовое изделие</label><select id="asmEditProduct" class="form-select" ${card ? 'disabled' : ''}>${products.filter(p => p.вид_конфигурации === 'ТИПОВОЕ').map(p => `<option value="${p.id}" ${p.id === card?.изделие.id ? 'selected' : ''}>${asmEscape(p.наименование)}</option>`).join('')}</select>
            <label for="asmEditDescription" class="mt-2">Описание</label><textarea id="asmEditDescription" class="form-control">${asmEscape(card?.описание || '')}</textarea>
            <h3 class="h5 mt-3">Места компонентов</h3><p class="small">Код используется в формулах. Компоненты выбираются из указанного класса и его потомков.</p><div id="asmEditSlots"></div><button class="btn btn-sm btn-outline-primary" onclick="asmAddSlot()">Добавить место</button>
            <h3 class="h5 mt-3">Правила совместимости</h3><p class="small">Ссылки: код_места.обозначение_параметра или изделие.обозначение_параметра. Доступны арифметика, AND, OR, IN и функции ПР7.</p><div id="asmEditRules"></div><button class="btn btn-sm btn-outline-primary" onclick="asmAddRule()">Добавить правило</button>
            <div id="asmEditError" class="text-danger my-2" role="alert"></div><div class="d-flex gap-2 mt-3"><button class="btn btn-primary" onclick="asmSaveTemplate()">Сохранить шаблон</button><button class="btn btn-secondary" onclick="document.getElementById('asmEditor').close()">Закрыть</button>${card ? '<button class="btn btn-outline-danger ms-auto" onclick="asmDeleteTemplate()">Удалить шаблон</button>' : ''}</div>`;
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
        <div class="col-md-5"><label>Класс</label><select class="form-select" data-field="класс_id">${asmState.editor.classes.map(c => `<option value="${c.id}" ${c.id === s.класс_id ? 'selected' : ''}>${asmEscape(c.название || c.name)}</option>`).join('')}</select></div>
        <div class="col-md-3"><label>Количество</label><input class="form-control" data-field="количество" type="number" min="0.001" step="any" value="${s.количество}"></div>
        <div class="col-md-6"><label>Компонент по умолчанию</label><select class="form-select" data-field="по_умолчанию_id"><option value="">Не выбирать</option>${asmState.editor.products.filter(p => p.вид_конфигурации !== 'ТИПОВОЕ').map(p => `<option value="${p.id}" ${p.id === s.по_умолчанию_id ? 'selected' : ''}>${asmEscape(p.наименование)}</option>`).join('')}</select></div>
        <div class="col-md-3 pt-4"><label><input data-field="обязательное" type="checkbox" ${s.обязательное ? 'checked' : ''}> Обязательно</label><button class="btn btn-sm text-danger" onclick="asmRemoveRow('места',${i})">Убрать</button></div></div></div>`).join('');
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
async function asmSaveTemplate() {
    asmCaptureEditor();
    const editor = asmState.editor;
    try {
        await apiRequest('/assembly/templates' + (editor.id ? '/' + editor.id : ''), editor.id ? 'PUT' : 'POST', {
            изделие_id: Number(document.getElementById('asmEditProduct').value), описание: document.getElementById('asmEditDescription').value,
            места: editor.места, правила: editor.правила
        });
        document.getElementById('asmEditor').close(); showToast('Шаблон сохранён'); await loadAssembly();
    } catch (e) { document.getElementById('asmEditError').textContent = e.message; }
}
async function asmDeleteTemplate() {
    if (!confirm('Удалить выбранный шаблон сборки?')) return;
    try {
        await apiRequest(`/assembly/templates/${asmState.editor.id}`, 'DELETE');
        document.getElementById('asmEditor').close(); await loadAssembly();
    } catch (e) { document.getElementById('asmEditError').textContent = e.message; }
}
