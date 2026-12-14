templ = '''<!DOCTYPE html>
        <html lang="ru">
        <head>
            <meta charset="UTF-8">
            <title>OZON — Поиск товаров (SymSpell)</title>
            <style>
                * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
                body { background: #FFFFFF; color: #070707; }
        
                /* Верхняя сервисная полоска как на Ozon */
                .topbar {
                    max-width: 1440px; margin: 0 auto; padding: 8px 32px 0;
                    display: flex; justify-content: space-between; align-items: center;
                    font-size: 12px; color: #707F8D;
                }
                .topbar-left, .topbar-right { display: flex; gap: 16px; align-items: center; }
                .city { color: #005BFF; font-weight: 500; cursor: pointer; }
        
                /* Основная шапка Ozon */
                .header {
                    position: sticky; top: 0; z-index: 100; background: #FFFFFF;
                    padding: 14px 32px; display: flex; align-items: center; gap: 18px;
                    max-width: 1440px; margin: 0 auto;
                }
                .logo {
                    font-size: 30px; font-weight: 900; letter-spacing: 0.5px; color: #005BFF;
                    cursor: pointer; display: flex; align-items: center; gap: 6px; user-select: none;
                }
                .logo-badge {
                    font-size: 11px; background: #10C44C; color: #FFF;
                    padding: 2px 7px; border-radius: 6px; font-weight: 700; letter-spacing: 0;
                }
                .catalog-btn {
                    background: #005BFF; color: #FFF; border: none; padding: 11px 18px;
                    border-radius: 10px; font-size: 15px; font-weight: 600; cursor: pointer;
                    display: flex; align-items: center; gap: 8px; white-space: nowrap;
                }
                .catalog-btn:hover { background: #004ED6; }
        
                /* Поисковая строка Ozon */
                .search-wrap {
                    flex: 1; display: flex; align-items: center;
                    border: 2px solid #005BFF; border-radius: 12px;
                    overflow: hidden; background: #005BFF; height: 44px;
                }
                .search-scope {
                    background: #F2F5F9; color: #070707; font-size: 13px; font-weight: 500;
                    padding: 0 12px; height: 100%; display: flex; align-items: center;
                    border-radius: 10px 0 0 10px; white-space: nowrap; border-right: 1px solid #E5EBF2;
                }
                .search-input {
                    flex: 1; border: none; outline: none; padding: 0 14px;
                    font-size: 15px; height: 100%; background: #FFF;
                }
                .search-btn {
                    background: #005BFF; color: #FFF; border: none; width: 68px; height: 100%;
                    display: flex; align-items: center; justify-content: center; cursor: pointer;
                }
                .search-btn:hover { background: #004ED6; }
        
                .header-icons { display: flex; gap: 22px; font-size: 12px; color: #070707; }
                .icon-item {
                    cursor: pointer; display: flex; flex-direction: column; align-items: center;
                    gap: 4px; min-width: 52px; color: #070707;
                }
                .icon-item:hover { color: #005BFF; }
        
                /* Категории под шапкой */
                .subnav {
                    max-width: 1440px; margin: 0 auto; padding: 0 32px 14px;
                    display: flex; gap: 22px; font-size: 14px; border-bottom: 1px solid #F2F5F9;
                }
                .subnav span { cursor: pointer; }
                .subnav span:hover { color: #005BFF; }
                .subnav .fresh { color: #10C44C; font-weight: 600; }
                .subnav .sale { color: #F91155; font-weight: 600; }
        
                .container { max-width: 1440px; margin: 20px auto 48px; padding: 0 32px; }
        
                /* Быстрые тесты */
                .demo-bar {
                    display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
                    margin-bottom: 18px; font-size: 13px; color: #707F8D;
                }
                .chip {
                    background: #F2F5F9; color: #070707; padding: 6px 12px;
                    border-radius: 16px; cursor: pointer; transition: 0.15s; font-weight: 500;
                }
                .chip:hover { background: #E5EEFF; color: #005BFF; }
        
                /* Плашка исправления как на Ozon */
                .spell-banner {
                    background: #F2F5F9; border-radius: 14px; padding: 16px 20px;
                    margin-bottom: 14px; display: none; justify-content: space-between; align-items: center;
                }
                .spell-main { font-size: 18px; font-weight: 600; }
                .spell-sub { font-size: 14px; color: #707F8D; margin-top: 4px; }
                .spell-link { color: #005BFF; cursor: pointer; }
                .spell-link:hover { text-decoration: underline; }
                .banner-right { display: flex; align-items: center; gap: 10px; }
                .latency-badge {
                    font-size: 12px; font-family: monospace; color: #005BFF;
                    background: #E5EEFF; padding: 6px 10px; border-radius: 8px; font-weight: 600;
                }
                .toggle-btn {
                    background: #FFFFFF; border: 1px solid #D3DCE6; color: #070707;
                    padding: 6px 12px; border-radius: 8px; font-size: 13px; font-weight: 500; cursor: pointer;
                }
                .toggle-btn:hover { border-color: #005BFF; color: #005BFF; }
        
                /* Наглядная панель работы SymSpell */
                .xray {
                    background: #F8FAFC; border: 1px solid #E5EBF2; border-radius: 14px;
                    padding: 18px 20px; margin-bottom: 24px; display: none;
                }
                .xray-head {
                    display: flex; justify-content: space-between; align-items: center;
                    margin-bottom: 14px; font-size: 14px; font-weight: 700; color: #001A34;
                }
                .xray-meta { font-size: 12px; font-weight: 500; color: #707F8D; font-family: monospace; }
                .token-block {
                    background: #FFFFFF; border: 1px solid #E5EBF2; border-radius: 10px;
                    padding: 14px 16px; margin-bottom: 12px;
                }
                .token-block:last-child { margin-bottom: 0; }
                .token-title { font-size: 14px; font-weight: 600; margin-bottom: 10px; display: flex; align-items: center; gap: 8px; }
                .status-tag { font-size: 11px; padding: 2px 8px; border-radius: 6px; font-weight: 600; }
                .st-corrected { background: #E6F8EC; color: #10C44C; }
                .st-exact { background: #E5EEFF; color: #005BFF; }
                .st-not_found { background: #FFE8EE; color: #F91155; }
        
                .steps-grid { display: grid; grid-template-columns: 1fr 1fr 1.4fr; gap: 14px; }
                @media (max-width: 960px) { .steps-grid { grid-template-columns: 1fr; } }
                .step-box { background: #F5F7FA; border-radius: 8px; padding: 10px 12px; }
                .step-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.4px; color: #707F8D; font-weight: 700; margin-bottom: 8px; }
                .pill-list { display: flex; flex-wrap: wrap; gap: 5px; }
                .pill {
                    font-family: monospace; font-size: 12px; background: #FFFFFF;
                    border: 1px solid #DCE3EC; padding: 2px 7px; border-radius: 6px; color: #070707;
                }
                .pill.hit { background: #E5EEFF; border-color: #005BFF; color: #005BFF; font-weight: 600; }
        
                .dp-table { width: 100%; border-collapse: collapse; font-size: 12px; }
                .dp-table th, .dp-table td { text-align: left; padding: 5px 6px; border-bottom: 1px solid #E5EBF2; }
                .dp-table th { color: #707F8D; font-weight: 600; }
                .row-win { background: #E6F8EC; font-weight: 600; }
                .row-drop { color: #99A3AE; text-decoration: line-through; }
        
                /* Сетка товаров Ozon */
                .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(228px, 1fr)); gap: 20px; }
                .card {
                    display: flex; flex-direction: column; justify-content: space-between;
                    border-radius: 14px; padding: 12px; transition: 0.18s;
                }
                .card:hover { box-shadow: 0 6px 24px rgba(0, 26, 52, 0.09); }
                .card-img {
                    border-radius: 12px; height: 220px; display: flex; align-items: center;
                    justify-content: center; font-size: 76px; margin-bottom: 12px; position: relative;
                }2AE; font-size: 13px; text-decoration: line-through; }
                .ozon-card-label { font-size: 12px; color: #10C44C; margin-bottom: 6px; font-weight: 500; }
                .card-title { font-size: 14px; line-height: 1.35; margin-bottom: 8px; color: #070707; }
                .rating { font-size: 13px; color: #707F8D; margin-bottom: 12px; }
                .rating span { color: #FFA800; }
                .buy-btn {
                    width: 100%; background: #005BFF; color: #FFF; border: none;
                    padding: 11px; border-radius: 10px; font-size: 14px; font-weight: 600; cursor: pointer;
                }
                .buy-btn:hover { background: #004ED6; }
                .empty { text-align: center; padding: 60px 20px; color: #707F8D; font-size: 16px; }
            </style>
        </head>
        <body>
            <div class="topbar">
                <div class="topbar-left">
                    <span class="city">📍 Санкт-Петербург</span>
                    <span>Доставка Ozon fresh от 15 минут</span>
                </div>
                <div class="topbar-right">
                    <span>Стать продавцом</span>
                    <span>Покупать как компания</span>
                    <span>Помощь</span>
                </div>
            </div>
        
            <header class="header">
                <div class="logo" onclick="resetSearch()">OZON <span class="logo-badge">fresh</span></div>
                <button class="catalog-btn">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>
                    Каталог
                </button>
                <div class="search-wrap">
                    <div class="search-scope">Ozon fresh</div>
                    <input id="searchInput" class="search-input" type="text" placeholder="Искать на Ozon" onkeydown="if(event.key==='Enter') doSearch(false)">
                    <button class="search-btn" onclick="doSearch(false)">
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="11" cy="11" r="7"/><line x1="20" y1="20" x2="16.65" y2="16.65"/></svg>
                    </button>
                </div>
                <div class="header-icons">
                    <div class="icon-item">
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="8" r="4"/><path d="M4 20c0-4 4-6 8-6s8 2 8 6"/></svg>
                        Войти
                    </div>
                    <div class="icon-item">
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 8l-9-5-9 5v8l9 5 9-5V8z"/><path d="M3.3 7L12 12l8.7-5M12 22V12"/></svg>
                        Заказы
                    </div>
                    <div class="icon-item">
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21l7.8-7.5 1-1.1a5.5 5.5 0 0 0 0-7.8z"/></svg>
                        Избранное
                    </div>
                    <div class="icon-item">
                        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l2.5 12h11l2-8H6.5"/></svg>
                        Корзина
                    </div>
                </div>
            </header>
        
            <nav class="subnav">
                <span class="fresh">Ozon fresh</span>
                <span>Ozon Карта</span>
                <span>Билеты, отели</span>
                <span>Одежда и обувь</span>
                <span>Электроника</span>
                <span>Дом и сад</span>
                <span class="sale">Акции</span>
            </nav>
        
            <main class="container">

        
                <div id="spellBanner" class="spell-banner">
                    <div>
                        <div class="spell-main">Показаны результаты по запросу «<span id="correctedText"></span>»</div>
                        <div class="spell-sub">Искать вместо этого «<a class="spell-link" id="originalLink" onclick="doSearch(true)"></a>»</div>
                    </div>
                    <div class="banner-right">
                        <div id="latencyBadge" class="latency-badge"></div>
                        <button class="toggle-btn" onclick="toggleXray()">Как сработал SymSpell ▾</button>
                    </div>
                </div>
        
                <div id="xrayPanel" class="xray">
                    <div class="xray-head">
                        <span>Наглядный разбор работы SymSpell (max_dist = 2)</span>
                        <span id="xrayMeta" class="xray-meta"></span>
                    </div>
                    <div id="xrayBody"></div>
                </div>
        
                <div id="grid" class="grid"></div>
            </main>
        
            <script>
                let xrayOpen = true;
        
                function toggleXray() {
                    xrayOpen = !xrayOpen;
                    document.getElementById('xrayPanel').style.display = xrayOpen ? 'block' : 'none';
                }
                function quickSearch(q) {
                    document.getElementById('searchInput').value = q;
                    doSearch(false);
                }
                function resetSearch() {
                    document.getElementById('searchInput').value = '';
                    doSearch(false);
                }
        
                function renderXray(data) {
                    const panel = document.getElementById('xrayPanel');
                    if (!data.trace || !data.trace.length) {
                        panel.style.display = 'none';
                        return;
                    }
                    document.getElementById('xrayMeta').innerText = `Индекс удалений: ${data.index_size} ключей · Время: ${data.latency_ms} мс`;
        
                    const statusLabels = {
                        corrected: ['Исправлено', 'st-corrected'],
                        exact: ['Точное совпадение в словаре', 'st-exact'],
                        not_found: ['Кандидаты не найдены', 'st-not_found']
                    };
        
                    document.getElementById('xrayBody').innerHTML = data.trace.map(t => {
                        const [label, cls] = statusLabels[t.status] || ['', ''];
                        const hitSet = new Set(t.matched_keys);
        
                        const deletesHtml = t.deletes.length
                            ? t.deletes.map(d => `<span class="pill ${hitSet.has(d) ? 'hit' : ''}">${d}</span>`).join('')
                              + (t.total_deletes > t.deletes.length ? `<span class="pill">+ ещё ${t.total_deletes - t.deletes.length}</span>` : '')
                            : '<span class="pill">Не требуется (d = 0)</span>';
        
                        const keysHtml = t.matched_keys.length
                            ? t.matched_keys.map(k => `<span class="pill hit">${k}</span>`).join('')
                            : '<span class="pill">Совпадений нет</span>';
        
                        const candRows = t.candidates.length
                            ? `<table class="dp-table">
                                <tr><th>Кандидат</th><th>DP dist</th><th>Частота</th><th>Итог</th></tr>
                                ${t.candidates.map(c => `
                                    <tr class="${c.selected ? 'row-win' : (c.accepted ? '' : 'row-drop')}">
                                        <td>${c.term}</td>
                                        <td>d = ${c.dist}</td>
                                        <td>${c.freq.toLocaleString('ru-RU')}</td>
                                        <td>${c.selected ? '✓ Выбран' : (c.accepted ? 'Альтернатива' : 'Отсеян')}</td>
                                    </tr>
                                `).join('')}
                               </table>`
                            : '<span class="pill">Пусто</span>';
        
                        return `
                        <div class="token-block">
                            <div class="token-title">
                                <span>«${t.input}» → «${t.output}»</span>
                                <span class="status-tag ${cls}">${label}</span>
                            </div>
                            <div class="steps-grid">
                                <div class="step-box">
                                    <div class="step-label">Шаг 1 · Удаления запроса</div>
                                    <div class="pill-list">${deletesHtml}</div>
                                </div>
                                <div class="step-box">
                                    <div class="step-label">Шаг 2 · O(1) совпадения в индексе</div>
                                    <div class="pill-list">${keysHtml}</div>
                                </div>
                                <div class="step-box">
                                    <div class="step-label">Шаг 3 · DP-фильтр (Дамерау-Левенштейн)</div>
                                    ${candRows}
                                </div>
                            </div>
                        </div>`;
                    }).join('');
        
                    panel.style.display = xrayOpen ? 'block' : 'none';
                }
        
                async function doSearch(forceOriginal) {
                    const q = document.getElementById('searchInput').value;
                    const res = await fetch('/api/search', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({query: q, force_original: forceOriginal})
                    });
                    const data = await res.json();
        
                    const banner = document.getElementById('spellBanner');
                    if (data.was_corrected) {
                        banner.style.display = 'flex';
                        document.getElementById('correctedText').innerText = data.corrected;
                        document.getElementById('originalLink').innerText = data.original;
                        document.getElementById('latencyBadge').innerText = `SymSpell: ${data.latency_ms} мс`;
                    } else {
                        banner.style.display = 'none';
                    }
        
                    renderXray(data);
        
                    const grid = document.getElementById('grid');
                    if (!data.products.length) {
                        grid.innerHTML = '<div class="empty">По вашему запросу ничего не найдено</div>';
                        return;
                    }
        
                    grid.innerHTML = data.products.map(p => {
                        const disc = Math.round((1 - p.price / p.old_price) * 100);
                        return `
                        <div class="card">
                            <div>
                                <div class="card-img" style="background:${p.bg}">
                                    ${p.img}
                                    <div class="discount-tag">−${disc}%</div>
                                </div>
                                <div class="price-row">
                                    <span class="price-ozon">${p.price} ₽</span>
                                    <span class="price-old">${p.old_price} ₽</span>
                                </div>
                                <div class="ozon-card-label">c Ozon Картой</div>
                                <div class="card-title">${p.name}</div>
                                <div class="rating"><span>★</span> ${p.rating} · ${p.reviews} отзывов</div>
                            </div>
                            <button class="buy-btn">В корзину</button>
                        </div>`;
                    }).join('');
                }
        
                doSearch(false);
            </script>
        </body>
        </html>'''