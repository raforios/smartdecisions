'use strict';

/**
 * Administración › Empresas — the customers of the platform (ADMIN only).
 *
 * A company is the `client` its users share and every service keys its data
 * by, so its name never changes; its NIT, its sector, whether it bought
 * SmartBilling and whether it is active do. One
 * with users is not removed, it is deactivated (AUTH refuses it with
 * COMPANY_HAS_USERS). A company that comes through DETESIM is given here
 * its own WMS portal (a subdomain of wms-vender.com) and its own database:
 * the WMS creates and prepares it.
 */
document.addEventListener('DOMContentLoaded', () => {
    if (!window.SD_AUTH.isAuthenticated() || !window.SD_CONFIG.API_URL) return;
    const { qs, toast, setButtonBusy } = window.SD_UI;
    const icon = window.SD_ICONS.svg;
    const API = window.SD_API;
    const BASE = `${window.SD_CONFIG.API_URL}/v1/auth/companies`;
    const TENANTS = `${window.SD_CONFIG.API_URL}/v1/wms/tenants`;
    // The partner's domain: each of its companies is reached by a subdomain of it.
    const WMS_DOMAIN = 'wms-vender.com';
    const escape = (text) => String(text == null ? '' : text)
        .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;');

    // AUTH answers with codes; the words live here.
    const ERRORS = {
        COMPANY_NOT_FOUND: 'Esa empresa ya no existe.',
        DUPLICATE_COMPANY: 'Ya hay una empresa con ese nombre.',
        COMPANY_HAS_USERS: 'La empresa tiene usuarios: no se elimina, se deja inactiva.',
        COMPANY_INACTIVE: 'La empresa está inactiva.',
        TENANT_EXISTS: 'Esa empresa ya tiene su WMS propio.',
        SUBDOMAIN_TAKEN: 'Ese subdominio ya es de otra empresa.',
        DATABASE_EXISTS: 'Ya hay una base con ese nombre: elige otro subdominio.',
        ROLE_NOT_ALLOWED: 'Sólo un administrador da de alta el WMS de una empresa.'
    };
    // The sectors AUTH accepts, in Spanish, in the order they are offered.
    const SECTORS = {
        FOOD_AND_DRINKS: 'Comidas y bebidas', RETAIL: 'Consumo minorista',
        WHOLESALE: 'Consumo mayorista', HOME_SERVICES: 'Oficios a domicilio',
        WORKSHOP: 'Taller', HEALTH: 'Salud', TRANSPORT: 'Transporte',
        COURIER: 'Mensajería', PERSONAL_FINANCE: 'Finanzas personales'
    };
    const failure = (error, fallback) => {
        const code = error && (error.code || error.message);
        if (ERRORS[code]) return ERRORS[code];
        if (error && error.status === 422) return 'Revisa los datos: el nombre de 3 a 50 letras y el NIT sólo con números.';
        return fallback;
    };

    const state = { companies: [], editing: null, tenants: new Map(), wmsFor: null };
    const note = (text, kind) => {
        const element = qs('#companiesNote');
        element.className = `form-note${kind ? ` ${kind}` : ''}`;
        element.textContent = text || '';
    };

    async function load() {
        try {
            state.companies = await API.get(BASE);
            // The WMS may be down: the companies still show, without their portals.
            const tenants = await API.get(TENANTS).catch(() => null);
            state.tenants = new Map((tenants ? tenants.items : []).map((one) => [one.client, one]));
            paint();
            note('');
            qs('#companyNew').disabled = false;
        } catch (error) {
            note(failure(error, 'No se pudieron leer las empresas.'), 'error');
        }
    }

    function paint() {
        const text = qs('#companiesSearch').value.trim().toLowerCase();
        const rows = state.companies.filter((company) => !text ||
            `${company.name} ${company.tax_id || ''}`.toLowerCase().includes(text));
        qs('#companiesCount').textContent = `${rows.length} de ${state.companies.length} empresas.`;
        qs('#companiesTable tbody').innerHTML = rows.map((company) => `
            <tr>
                <td><b>${escape(company.name)}</b></td>
                <td>${escape(company.tax_id || '—')}</td>
                <td>${escape(SECTORS[company.sector] || 'Sin rubro')}</td>
                <td>${company.includes_billing ? 'Sí' : 'No'}</td>
                <td>${state.tenants.has(company.name)
                    ? `<span class="code">${escape(state.tenants.get(company.name).subdomain)}.${WMS_DOMAIN}</span>`
                    : '—'}</td>
                <td class="numeric">${company.users}</td>
                <td><span class="sd-status ${company.active ? 'is-on' : 'is-off'}">
                    ${company.active ? 'Activa' : 'Inactiva'}</span></td>
                <td class="row-actions">
                    <button type="button" class="btn-icon" data-tip="Editar" aria-label="Editar"
                            data-edit="${escape(company.name)}">${icon('edit')}</button>
                    ${state.tenants.has(company.name) ? '' : `<button type="button" class="btn-icon"
                            data-tip="Dar de alta su WMS (DETESIM)" aria-label="Dar de alta su WMS"
                            data-wms="${escape(company.name)}">${icon('stock')}</button>`}
                    ${company.users ? '' : `<button type="button" class="btn-icon is-delete" data-tip="Eliminar"
                            aria-label="Eliminar" data-delete="${escape(company.name)}">${icon('trash')}</button>`}
                </td>
            </tr>`).join('');
    }

    function openForm(company) {
        state.editing = company || null;
        const creating = !company;
        qs('#companyFormTitle').textContent = creating ? 'Nueva empresa' : `Editar ${company.name}`;
        qs('#companyNameField').hidden = !creating;
        qs('#companyActiveField').hidden = creating;
        qs('#companyName').value = '';
        qs('#companyTaxId').value = creating ? '' : (company.tax_id || '');
        qs('#companyActive').value = creating ? 'true' : String(company.active);
        qs('#companySector').innerHTML = '<option value="">Sin rubro</option>' +
            Object.entries(SECTORS).map(([code, label]) =>
                `<option value="${code}">${escape(label)}</option>`).join('');
        qs('#companySector').value = (company && company.sector) || '';
        qs('#companyBilling').value = String(Boolean(company && company.includes_billing));
        qs('#companyForm').hidden = false;
        qs(creating ? '#companyName' : '#companyTaxId').focus();
    }

    function closeForm() {
        state.editing = null;
        qs('#companyForm').hidden = true;
        qs('#companiesTable').scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    async function save(button) {
        const taxId = qs('#companyTaxId').value.trim() || null;
        if (taxId && !/^\d{5,20}$/.test(taxId)) { note('El NIT lleva sólo números, de 5 a 20.', 'error'); return; }
        const profile = { sector: qs('#companySector').value || null,
                          includes_billing: qs('#companyBilling').value === 'true' };
        const done = setButtonBusy(button, 'Guardando…');
        try {
            if (state.editing) {
                await API.patch(`${BASE}/${encodeURIComponent(state.editing.name)}`,
                    { tax_id: taxId, active: qs('#companyActive').value === 'true', ...profile });
                toast(`Empresa ${state.editing.name} actualizada.`, 'success');
            } else {
                const name = qs('#companyName').value.trim();
                if (name.length < 3) { note('Escribe el nombre de la empresa.', 'error'); return; }
                await API.post(BASE, { name, tax_id: taxId, ...profile });
                toast(`Empresa ${name} creada.`, 'success');
            }
            closeForm();
            await load();
        } catch (error) {
            note(failure(error, 'No se pudo guardar la empresa.'), 'error');
        } finally {
            done();
        }
    }

    /** First click asks, the second deletes: no browser dialogs in the portal. */
    async function remove(button) {
        const name = button.dataset.delete;
        if (button.dataset.confirm !== '1') {
            button.dataset.confirm = '1';
            button.dataset.tip = 'Confirmar eliminación';
            button.classList.add('is-danger');
            note(`Eliminar ${name} no se puede deshacer.`);
            return;
        }
        const done = setButtonBusy(button);
        try {
            await API.del(`${BASE}/${encodeURIComponent(name)}`);
            toast(`Empresa ${name} eliminada.`, 'success');
            note('');
            await load();
        } catch (error) {
            note(failure(error, 'No se pudo eliminar la empresa.'), 'error');
            done();
        }
    }

    function openWms(name) {
        state.wmsFor = name;
        qs('#companyForm').hidden = true;
        qs('#wmsFormTitle').textContent = `WMS propio de ${name}`;
        qs('#wmsSubdomain').value = '';
        previewWms();
        qs('#wmsForm').hidden = false;
        qs('#wmsSubdomain').focus();
    }

    function closeWms() {
        state.wmsFor = null;
        qs('#wmsForm').hidden = true;
    }

    function previewWms() {
        const subdomain = qs('#wmsSubdomain').value.trim();
        qs('#wmsPreview').textContent = subdomain
            ? `Entrará por ${subdomain}.${WMS_DOMAIN}; su base será wms_${subdomain.replaceAll('-', '_')}.` : '';
    }

    async function saveWms(button) {
        const subdomain = qs('#wmsSubdomain').value.trim();
        if (!/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/.test(subdomain)) {
            note('El subdominio lleva minúsculas, números y guiones, sin guion al principio ni al final.', 'error');
            return;
        }
        const done = setButtonBusy(button, 'Creando su base…');
        try {
            const tenant = await API.post(TENANTS, { client: state.wmsFor, subdomain });
            toast(`${tenant.client}: entra por ${tenant.subdomain}.${WMS_DOMAIN}, base ${tenant.database_name}.`, 'success');
            closeWms();
            await load();
        } catch (error) {
            note(failure(error, 'No se pudo dar de alta el WMS de la empresa.'), 'error');
        } finally {
            done();
        }
    }

    // The NIT only takes numbers, refused as typed (like the account codes).
    qs('#companyTaxId').addEventListener('beforeinput', (event) => {
        if (event.data && /\D/.test(event.data)) {
            event.preventDefault();
            note('El NIT lleva sólo números.', 'error');
        }
    });
    qs('#companiesSearch').addEventListener('input', paint);
    qs('#companyNew').addEventListener('click', () => { note(''); closeWms(); openForm(null); });
    qs('#wmsSubdomain').addEventListener('input', previewWms);
    qs('#wmsCancel').addEventListener('click', closeWms);
    qs('#wmsSave').addEventListener('click', (event) => saveWms(event.currentTarget));
    qs('#companyCancel').addEventListener('click', closeForm);
    qs('#companySave').addEventListener('click', (event) => save(event.currentTarget));
    qs('#companiesTable').addEventListener('click', (event) => {
        const edit = event.target.closest('[data-edit]');
        if (edit) {
            note('');
            closeWms();
            openForm(state.companies.find((company) => company.name === edit.dataset.edit));
            return;
        }
        const wms = event.target.closest('[data-wms]');
        if (wms) {
            note('');
            openWms(wms.dataset.wms);
            return;
        }
        const del = event.target.closest('[data-delete]');
        if (del) remove(del);
    });

    load();
});
