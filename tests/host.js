// Synthetic Power BI host for the Zone Gauge test harness (real-scrollbar fix round 1).
// Runs in the page next to the compiled bundle (window.ReviewVisual.Visual). Adapted from
// pbiProgressBarCard/tests/host.js. This file never reaches the .pbiviz package (it lives in tests/,
// which pbiviz does not bundle: only src/visual.ts and what it imports are compiled).
const ZG_HARNESS_SENTINEL = "ZG_HARNESS_SENTINEL_7c31";

(function () {
    const TAGS = { '@@undef': undefined, '@@Inf': Infinity, '@@-Inf': -Infinity, '@@NaN': NaN };
    const decode = value => (typeof value === 'string' && Object.prototype.hasOwnProperty.call(TAGS, value)) ? TAGS[value] : value;
    const has = (r, key) => Object.prototype.hasOwnProperty.call(r, key);

    // Measure roles in capabilities.json order.
    const MEASURES = ['value', 'target', 'comparison', 'minimum', 'maximum'];

    // rows: [{category?, value?, target?, comparison?, minimum?, maximum?}] -> categorical dataView.
    // The category column exists only when some row carries `category`; a measure column only when some
    // row carries its key. options.formats: {value: '0.0%', ...} (model format strings, default '#,0.0').
    function buildDataView(rows, objects, options = {}) {
        const columns = [];
        const categorical = {};
        if (rows.some(r => has(r, 'category'))) {
            const source = { displayName: 'Category', queryName: 't.category', roles: { category: true }, type: { text: true } };
            columns.push(source);
            categorical.categories = [{ source, values: rows.map(r => decode(r.category)), identity: rows.map((r, i) => ({ index: i })) }];
        }
        const values = [];
        const formats = options.formats || {};
        for (const role of MEASURES) {
            if (!rows.some(r => has(r, role))) continue;
            const source = { displayName: role, queryName: `t.${role}`, roles: { [role]: true }, type: { numeric: true },
                             format: formats[role] !== undefined ? formats[role] : '#,0.0', isMeasure: true };
            columns.push(source);
            values.push({ source, values: rows.map(r => decode(has(r, role) ? r[role] : null)) });
        }
        values.grouped = () => [{ values }];
        categorical.values = values;
        return { metadata: { columns, objects: objects || {} }, categorical };
    }

    function makeHost(config, receipts) {
        const makeIdentity = index => ({
            index, getKey: () => `cat:${index}`, equals: o => !!o && o.getKey() === `cat:${index}`,
            includes: o => !!o && o.getKey() === `cat:${index}`, hasIdentity: () => true,
            getSelector: () => ({ data: [{ index }] }), getSelectorsByColumn: () => ({}),
        });
        const makeBuilder = () => {
            let index = -1;
            const builder = {
                withTable: () => builder, withSeries: () => builder, withMeasure: () => builder,
                withCategory: (column, i) => { index = i; return builder; },
                createSelectionId: () => makeIdentity(index),
            };
            return builder;
        };
        // Desktop findings round 3: the selection manager records every call in window.ZG_SEL so a click case can
        // read what a click did. Until something is selected it answers exactly as the old stub did.
        const selLog = window.ZG_SEL = window.ZG_SEL || { calls: [] };
        const keyOf = id => (id && id.getKey ? id.getKey() : null);
        let selected = [];
        const selection = {
            select: (id, multi) => {
                selLog.calls.push({ op: 'select', key: keyOf(id), multi: !!multi });
                selected = multi ? selected.filter(s => keyOf(s) !== keyOf(id)).concat([id]) : [id];
                return Promise.resolve(selected);
            },
            clear: () => { selLog.calls.push({ op: 'clear' }); selected = []; return Promise.resolve([]); },
            getSelectionIds: () => selected,
            showContextMenu: (id) => { selLog.calls.push({ op: 'menu', key: keyOf(id) }); return Promise.resolve(); },
            registerOnSelectCallback: () => {}, hasSelection: () => selected.length > 0,
        };
        const hc = !!config.highContrast;
        const page = config.pageBackground || '#ffffff';
        const host = {
            colorPalette: {
                isHighContrast: hc,
                foreground: { value: hc ? (config.hcForeground || '#ffffff') : '#14141f' },
                background: { value: hc ? (config.hcBackground || '#000000') : page },
                hyperlink: { value: '#ffff00' }, foregroundSelected: { value: '#ffff00' },
                getColor: () => ({ value: '#0078d4' }),
            },
            locale: 'en-US',
            hostCapabilities: { allowInteractions: true },
            createSelectionIdBuilder: makeBuilder,
            createSelectionManager: () => selection,
            createLocalizationManager: () => ({ getDisplayName: key => (config.strings && config.strings[key] !== undefined) ? config.strings[key] : key }),
            tooltipService: { show: () => {}, hide: () => {}, move: () => {}, enabled: () => true },
            eventService: {
                renderingStarted: () => { receipts.started++; },
                renderingFinished: () => { receipts.finished++; },
                renderingFailed: (...args) => { receipts.failed.push(args.slice(1).map(v => String(v))); },
            },
            persistProperties: () => {}, applyJsonFilter: () => {}, launchUrl: () => {},
        };
        let resolveLicence;
        receipts.licence = new Promise(resolve => { resolveLicence = resolve; });
        const plans = { isLicenseInfoAvailable: true, isLicenseUnsupportedEnv: false, plans: [{ state: 1, spIdentifier: 'review-plan' }] };
        host.licenseManager = {
            getAvailableServicePlans: () => { receipts.licenceCalls++; return Promise.resolve(plans).then(p => { setTimeout(resolveLicence, 0); return p; }); },
            notifyLicenseRequired: () => Promise.resolve(true),
            notifyFeatureBlocked: () => Promise.resolve(true),
            clearLicenseNotification: () => Promise.resolve(),
        };
        // a host that never calls the licence API still settles
        setTimeout(resolveLicence, 300);
        return host;
    }

    const instances = {};

    // config: {width, height, pageBackground, highContrast, objects, rows, noDataView, strings, formats}
    function mountVisual(config, hostId = 'host') {
        let root = document.getElementById(hostId);
        if (!root) {
            root = document.createElement('div');
            root.id = hostId;
            document.body.appendChild(root);
        }
        root.style.width = `${config.width}px`;
        root.style.height = `${config.height}px`;
        document.body.style.background = config.pageBackground || '#ffffff';
        const receipts = { failed: [], started: 0, finished: 0, licenceCalls: 0 };
        const host = makeHost(config, receipts);
        const visual = new window.ReviewVisual.Visual({ element: root, host });
        const inst = { root, receipts, visual, config, host };
        instances[hostId] = inst;
        inst.options = {
            type: 2, viewport: { width: config.width, height: config.height },
            dataViews: config.noDataView ? [] : [buildDataView(config.rows || [], config.objects, config)],
        };
        visual.update(inst.options);
        return true;
    }

    const frame = () => new Promise(resolve => requestAnimationFrame(() => resolve()));
    // Settle rule: licence resolved (the gate re-renders on resolution), no running animations, two frames, 100 ms.
    async function settle(hostId = 'host') {
        const inst = instances[hostId];
        await inst.receipts.licence;
        await new Promise(r => setTimeout(r, 20));
        const deadline = Date.now() + 4000;
        while (document.getAnimations().length > 0 && Date.now() < deadline) await new Promise(r => setTimeout(r, 25));
        await frame(); await frame();
        await new Promise(r => setTimeout(r, 100));
        return { failed: inst.receipts.failed, started: inst.receipts.started, finished: inst.receipts.finished, licenceCalls: inst.receipts.licenceCalls };
    }

    window.ZG = { buildDataView, mountVisual, settle, instances, decode, sentinel: ZG_HARNESS_SENTINEL };
})();
