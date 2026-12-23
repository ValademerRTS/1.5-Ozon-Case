templ = '''<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <title>Ozon Fresh · V2 + SAGE</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
        body { background: #FFFFFF; color: #070707; }
        .topbar { max-width: 1440px; margin: 0 auto; padding: 8px 32px 0; display: flex; justify-content: space-between; align-items: center; font-size: 12px; color: #707F8D; }
        .topbar-left, .topbar-right { display: flex; gap: 16px; align-items: center; }
        .city { color: #005BFF; font-weight: 500; cursor: pointer; }
        .header { position: sticky; top: 0; z-index: 100; background: #FFFFFF; padding: 14px 32px; display: flex; align-items: center; gap: 18px; max-width: 1440px; margin: 0 auto; }
        .logo { font-size: 30px; font-weight: 900; letter-spacing: 0.5px; color: #005BFF; cursor: pointer; display: flex; align-items: center; gap: 6px; user-select: none; }
        .logo-badge { font-size: 11px; background: #10C44C; color: #FFF; padding: 2px 7px; border-radius: 6px; font-weight: 700; }
        .search-wrap { flex: 1; display: flex; align-items: center; border: 2px solid #005BFF; border-radius: 12px; overflow: hidden; background: #005BFF; height: 44px; }
        .search-scope { background: #F2F5F9; color: #070707; font-size: 13px; font-weight: 500; padding: 0 12px; height: 100%; display: flex; align-items: center; border-right: 1px solid #E5EBF2; }
        .search-input { flex: 1; border: none; outline: none; padding: 0 14px; font-size: 15px; height: 100%; background: #FFF; }
        .search-btn { background: #005BFF; color: #FFF; border: none; width: 68px; height: 100%; display: flex; align-items: center; justify-content: center; cursor: pointer; }
        .container { max-width: 1440px; margin: 20px auto 48px; padding: 0 32px; }
        .demo-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; font-size: 13px; color: #707F8D; }
        .chip { background: #F2F5F9; color: #070707; padding: 6px 12px; border-radius: 16px; cursor: pointer; font-weight: 500; }
        .chip:hover { background: #E5EEFF; color: #005BFF; }
        .spell-banner { background: #F2F5F9; border-radius: 14px; padding: 16px 20px; margin-bottom: 14px; display: none; justify-content: space-between; align-items: center; }
        .spell-main { font-size: 18px; font-weight: 600; }
        .spell-sub { font-size: 14px; color: #707F8D; margin-top: 4px; }
        .spell-link { color: #005BFF; cursor: pointer; font-weight: 600; }
        .spell-link:hover { text-decoration: underline; }
        .banner-right { display: flex; align-items: center; gap: 10px; }
        .latency-badge { font-size: 12px; font-family: monospace; color: #005BFF; background: #E5EEFF; padding: 6px 10px; border-radius: 8px; font-weight: 600; }
        .toggle-btn { background: #FFFFFF; border: 1px solid #D3DCE6; padding: 6px 12px; border-radius: 8px; font-size: 13px; cursor: pointer; }
        .xray { background: #F8FAFC; border: 1px solid #E5EBF2; border-radius: 14px; padding: 18px 20px; margin-bottom: 24px; display: none; }
        .xray-head { display: flex; justify-content: space-between; margin-bottom: 14px; font-size: 14px; font-weight: 700; }
        .token-block { background: #FFFFFF; border: 1px solid #E5EBF2; border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; }
        .token-title { font-size: 14px; font-weight: 600; margin-bottom: 8px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .status-tag { font-size: 11px; padding: 2px 8px; border-radius: 6px; font-weight: 700; }
        .st-AUTO_FIX { background: #E6F8EC; color: #10C44C; }
        .st-SUGGEST { background: #FFF4E5; color: #E67E00; }
        .st-KEEP { background: #E5EEFF; color: #005BFF; }
        .dp-table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
        .dp-table th, .dp-table td { text-align: left; padding: 6px; border-bottom: 1px solid #E5EBF2; }
        .dp-table th { color: #707F8D; }
        .row-win { background: #E6F8EC; font-weight: 600; }
        .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(228px, 1fr)); gap: 20px; }
        .card { display: flex; flex-direction: column; justify-content: space-between; border-radius: 14px; padding: 12px; }
        .card:hover { box-shadow: 0 6px 24px rgba(0, 26, 52, 0.09); }
        .card-img { border-radius: 12px; height: 220px; display: flex; align-items: center; justify-content: center; font-size: 76px; margin-bottom: 12px; position: relative; }
        .discount-tag { position: absolute; bottom: 8px; left: 8px; background: #F91155; color: #FFF; font-size: 12px; font-weight: 700; padding: 3px 7px; border-radius: 6px; }
        .price-row { display: flex; align-items: baseline; gap: 8px; margin-bottom: 3px; }
        .price-ozon { color: #10C44C; font-size: 21px; font-weight: 700; }
        .price-old { color: #99A3AE; font-size: 13px; text-decoration: line-through; }
        .card-title { font-size: 14px; line-height: 1.35; margin-bottom: 8px; }
        .rating { font-size: 13px; color: #707F8D; margin-bottom: 12px; }
        .buy-btn { width: 100%; background: #005BFF; color: #FFF; border: none; padding: 11px; border-radius: 10px; font-size: 14px; font-weight: 600; cursor: pointer; }
        .empty { text-align: center; padding: 60px 20px; color: #707F8D; font-size: 16px; }
    </style>
</head>
<body>
    <header class="header">
        <div class="logo" onclick="resetSearch()">OZON <span class="logo-badge">fresh</span></div>
        <div class="search-wrap">
            <div class="search-scope">Ozon fresh</div>
            <input id="searchInput" class="search-input" type="text" placeholder="Искать на Ozon" onkeydown="if(event.key==='Enter') doSearch(false)">
            <button class="search-btn" onclick="doSearch(false)">🔍</button>
        </div>
    </header>

    <main class="container">
        <div class="demo-bar">
            <span>Быстрые тесты:</span>
            <span class="chip" onclick="quickSearch('масдам')">масдам</span>
            <span class="chip" onclick="quickSearch('комар')">комар</span>
            <span class="chip" onclick="quickSearch('иаслин')">иаслин</span>
            <span class="chip" onclick="quickSearch('малако')">малако (опечатка)</span>
            <span class="chip" onclick="quickSearch('vjkjrj')">vjkjrj (раскладка)</span>
            <span class="chip" onclick="quickSearch('сырроссийский')">сырроссийский (слитно)</span>
            <span class="chip" onclick="quickSearch('сасиски')">сасиски (фонетика)</span>
            <span class="chip" onclick="quickSearch('Epica')">Epica (Whitelist)</span>
        </div>

        <div id="spellBanner" class="spell-banner">
            <div id="bannerText"></div>
            <div class="banner-right">
                <div id="latencyBadge" class="latency-badge"></div>
                <button class="toggle-btn" onclick="toggleXray()">X-Ray пайплайна ▾</button>
            </div>
        </div>

        <div id="xrayPanel" class="xray">
            <div class="xray-head">
                <span>V2 + SAGE · разбор решения</span>
                <span id="xrayMeta" style="font-family:monospace; color:#707F8D; font-size:12px;"></span>
            </div>
            <div id="ranking"></div>
            <div id="xrayBody"></div>
        </div>

        <div id="grid" class="grid"></div>
    </main>

    <script>
        let xrayOpen = true;
        function escapeText(text) {
            const span = document.createElement('span');
            span.textContent = text;
            return span.innerHTML;
        }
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
            if (!data.trace || !data.trace.length) { panel.style.display = 'none'; return; }
            document.getElementById('xrayMeta').innerText = `Решение: ${data.decision} · Индекс: ${data.index_size} · ${data.latency_ms} мс`;
            document.getElementById('ranking').textContent = data.sage_trace?.length
                ? `Каскад V2 выбрал «${data.v2_corrected}». После оценки SAGE — «${data.corrected}».`
                : 'Каскад завершил обработку без вызова SAGE.';

            document.getElementById('xrayBody').innerHTML = data.trace.map(t => {
                const table = t.candidates.length ? `
                    <table class="dp-table">
                        <tr><th>Кандидат</th><th>Генератор</th><th>W-Dist</th><th>Частота</th><th>log P(c)</th><th>Биграмма</th><th>Score</th></tr>
                        ${t.candidates.map(c => `
                            <tr class="${c.selected ? 'row-win' : ''}">
                                <td>${escapeText(c.term)}</td><td>${c.source}</td><td>${c.w_dist}</td>
                                <td>${c.freq}</td><td>${c.log_p}</td><td>+${c.bigram}</td><td><b>${c.score}</b></td>
                            </tr>`).join('')}
                    </table>` : '';

                return `
                <div class="token-block">
                    <div class="token-title">
                        <span>«${escapeText(t.input)}» → «${escapeText(t.output)}»</span>
                        <span class="status-tag st-${t.decision}">${t.decision}</span>
                        <span style="font-size:12px; color:#707F8D;">${t.reason}</span>
                    </div>
                    ${table}
                </div>`;
            }).join('');
            panel.style.display = xrayOpen ? 'block' : 'none';
        }

        async function doSearch(forceOriginal) {
            const q = document.getElementById('searchInput').value;
            const res = await fetch('/api/search', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({query: q, force_original: forceOriginal, limit: 40})
            });
            const data = await res.json();

            const banner = document.getElementById('spellBanner');
            const bannerText = document.getElementById('bannerText');
            document.getElementById('latencyBadge').innerText = `${data.decision} · ${data.latency_ms} мс`;

            if (data.decision === 'AUTO_FIX') {
                banner.style.display = 'flex';
                bannerText.innerHTML = `
                    <div class="spell-main">Показаны результаты по запросу «${escapeText(data.corrected)}»</div>
                    <div class="spell-sub">Искать вместо этого «<a class="spell-link" onclick="doSearch(true)">${escapeText(data.original)}</a>»</div>`;
            } else if (data.decision === 'SUGGEST') {
                banner.style.display = 'flex';
                bannerText.innerHTML = `
                    <div class="spell-main">Возможно, вы имели в виду «<a class="spell-link">${escapeText(data.corrected)}</a>»?</div>
                    <div class="spell-sub">Показаны результаты по исходному запросу «${escapeText(data.original)}»</div>`;
                bannerText.querySelector('a').onclick = () => quickSearch(data.corrected);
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
                        <div class="card-img" style="background:${p.bg}">${p.img}<div class="discount-tag">−${disc}%</div></div>
                        <div class="price-row"><span class="price-ozon">${p.price} ₽</span><span class="price-old">${p.old_price} ₽</span></div>
                        <div class="card-title">${escapeText(p.name)}</div>
                        <div class="rating">★ ${p.rating} · ${p.reviews} отзывов</div>
                    </div>
                    <button class="buy-btn">В корзину</button>
                </div>`;
            }).join('');
        }
        doSearch(false);
    </script>
</body>
</html>'''
