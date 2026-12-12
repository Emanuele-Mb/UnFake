import { state } from './state.js';
import { ICONS, TONE_INTENSITY_TOOLTIP, tagTooltip, esc, escapeRegex } from './config.js';
import { renderCharts } from './charts.js';

export const DOM = {
    get searchSection()     { return document.getElementById("search-section"); },
    get resultsSection()    { return document.getElementById("results-section"); },
    get mainSearchInput()   { return document.getElementById("main-search-input"); },
    get inlineSearchInput() { return document.getElementById("inline-search-input"); },
    get queryLabel()        { return document.getElementById("query-label"); },
    get headlinesCount()    { return document.getElementById("headlines-count"); },
    get headlinesList()     { return document.getElementById("headlines-list"); },
    get sourceFilters()     { return document.getElementById("source-filters"); },
    get sentimentFilters()  { return document.getElementById("sentiment-filters"); },
    get analysisCol()       { return document.getElementById("analysis-col"); },
    get errorMsg()          { return document.getElementById("error-message"); },
    get feedbackSection()   { return document.getElementById("feedback-section"); }
};

// Renders placeholder skeleton cards while articles are loading
export function showSkeletons() {
    if (!DOM.headlinesList) return;
    DOM.headlinesList.innerHTML = `
    <div class="loading-cards">
    ${[1, 2, 3].map(() => `
        <div class="skeleton-card">
        <div class="skeleton-line" style="width:40%;height:12px;"></div>
        <div class="skeleton-line" style="width:90%;height:20px;margin-top:14px;"></div>
        <div class="skeleton-line" style="width:70%;height:16px;"></div>
        <div class="skeleton-line" style="width:50%;height:12px;"></div>
        </div>`).join("")}
        </div>`;
        if (DOM.analysisCol) DOM.analysisCol.style.display = "none";
}

// Builds sidebar checkboxes for filtering by media source and detected sentiment
export function buildFilters() {
    if (!DOM.sourceFilters || !DOM.sentimentFilters) return;

    const sources = [...new Set(state.allArticles.map(a => a.source))];
    const webSources = sources.filter(src => src.includes('.'));
    const traditionalSources = sources.filter(src => !src.includes('.'));

    DOM.sourceFilters.innerHTML = `<p class="filter-group-label" style="font-size:1.1rem; margin-bottom: 12px;">Sources</p>`;

    const allSelected = sources.length > 0 && state.selectedSources.length === sources.length;
    const tradSelected = traditionalSources.length > 0 && traditionalSources.every(s => state.selectedSources.includes(s));
    const webSelected = webSources.length > 0 && webSources.every(s => state.selectedSources.includes(s));

    // Safely re-renders results and rebuilds filter state on toggle
    const safeUpdate = () => {
        try {
            renderResults();
        } catch (err) {
            console.warn("Chart.js blocked render. Resetting view.", err);
            if (DOM.headlinesList) DOM.headlinesList.innerHTML = `<p style="padding: 20px; color: #666;">No sources selected. Select a source on the left.</p>`;
            if (DOM.headlinesCount) DOM.headlinesCount.textContent = "Headlines (0)";
        }
        buildFilters();
    };

    // Master source group toggles (All, Traditional, New Media)
    const masterTogglesContainer = document.createElement("div");
    masterTogglesContainer.style.display = "flex";
    masterTogglesContainer.style.flexDirection = "column";
    masterTogglesContainer.style.gap = "8px";
    masterTogglesContainer.style.borderBottom = "1px solid var(--border-light)";
    masterTogglesContainer.style.paddingBottom = "12px";
    masterTogglesContainer.style.marginBottom = "12px";

    const allLabel = document.createElement("label");
    allLabel.className = "filter-item";
    allLabel.style.fontWeight = "bold";
    allLabel.innerHTML = `<input type="checkbox" ${allSelected ? "checked" : ""} /><span>All Sources</span>`;
    allLabel.querySelector("input").addEventListener("change", (e) => {
        state.selectedSources = e.target.checked ? [...sources] : [];
        safeUpdate();
    });
    masterTogglesContainer.appendChild(allLabel);

    if (traditionalSources.length > 0) {
        const tradLabel = document.createElement("label");
        tradLabel.className = "filter-item";
        tradLabel.style.fontWeight = "600";
        tradLabel.style.marginLeft = "12px";
        tradLabel.innerHTML = `<input type="checkbox" ${tradSelected ? "checked" : ""} /><span style="color: #4f46e5;">All Traditional Media</span>`;
        tradLabel.querySelector("input").addEventListener("change", (e) => {
            if (e.target.checked) {
                traditionalSources.forEach(s => { if (!state.selectedSources.includes(s)) state.selectedSources.push(s); });
            } else {
                state.selectedSources = state.selectedSources.filter(s => !traditionalSources.includes(s));
            }
            safeUpdate();
        });
        masterTogglesContainer.appendChild(tradLabel);
    }

    if (webSources.length > 0) {
        const webLabel = document.createElement("label");
        webLabel.className = "filter-item";
        webLabel.style.fontWeight = "600";
        webLabel.style.marginLeft = "12px";
        webLabel.innerHTML = `<input type="checkbox" ${webSelected ? "checked" : ""} /><span style="color: #4f46e5;">All New Media</span>`;
        webLabel.querySelector("input").addEventListener("change", (e) => {
            if (e.target.checked) {
                webSources.forEach(s => { if (!state.selectedSources.includes(s)) state.selectedSources.push(s); });
            } else {
                state.selectedSources = state.selectedSources.filter(s => !webSources.includes(s));
            }
            safeUpdate();
        });
        masterTogglesContainer.appendChild(webLabel);
    }

    DOM.sourceFilters.appendChild(masterTogglesContainer);

    // Render individual source checkboxes split into Traditional and New Media columns
    const columnsContainer = document.createElement("div");
    columnsContainer.style.display = "grid";
    columnsContainer.style.gridTemplateColumns = "1fr 1fr";
    columnsContainer.style.gap = "16px";
    columnsContainer.style.width = "100%";
    columnsContainer.style.minWidth = "300px";

    const renderCategoryColumn = (sourceList, categoryTitle) => {
        const col = document.createElement("div");
        col.style.display = "flex";
        col.style.flexDirection = "column";
        col.style.gap = "6px";
        col.style.minWidth = "0";

        const catHeader = document.createElement("div");
        catHeader.style.fontWeight = "bold";
        catHeader.style.fontSize = "0.70rem";
        catHeader.style.textTransform = "uppercase";
        catHeader.style.color = "#6b7280";
        catHeader.style.borderBottom = "1px solid #e5e7eb";
        catHeader.style.paddingBottom = "4px";
        catHeader.style.marginBottom = "6px";
        catHeader.textContent = categoryTitle;
        col.appendChild(catHeader);

        sourceList.forEach(src => {
            const label = document.createElement("label");
            label.className = "filter-item";
            label.style.overflow = "hidden";
            label.style.textOverflow = "ellipsis";
            label.style.whiteSpace = "nowrap";

            label.innerHTML = `<input type="checkbox" ${state.selectedSources.includes(src) ? "checked" : ""}/><span title="${esc(src)}">${esc(src)}</span>`;

            label.querySelector("input").addEventListener("change", () => {
                if (state.selectedSources.includes(src)) {
                    state.selectedSources = state.selectedSources.filter(s => s !== src);
                } else {
                    state.selectedSources.push(src);
                }
                safeUpdate();
            });

            col.appendChild(label);
        });

        return col;
    };

    columnsContainer.appendChild(renderCategoryColumn(traditionalSources, "Traditional"));
    columnsContainer.appendChild(renderCategoryColumn(webSources, "New Media"));
    DOM.sourceFilters.appendChild(columnsContainer);

    // Build sentiment filter checkboxes
    const emotionsSet = new Set();
    state.allArticles.forEach(a => {
        if (Array.isArray(a.sentiment)) {
            a.sentiment.forEach(emo => emotionsSet.add(emo));
        } else {
            emotionsSet.add(a.sentiment);
        }
    });
    const emotions = [...emotionsSet];

    DOM.sentimentFilters.innerHTML = `<p class="filter-group-label" style="font-size:1.1rem; margin-top:20px; margin-bottom: 12px;">Sentiment</p>`;

    const allEmotionsSelected = emotions.length > 0 && state.selectedSentiments.length === emotions.length;
    const selectAllEmotions = document.createElement("label");
    selectAllEmotions.className = "filter-item";
    selectAllEmotions.style.fontWeight = "bold";
    selectAllEmotions.style.borderBottom = "1px solid var(--border-light)";
    selectAllEmotions.style.paddingBottom = "12px";
    selectAllEmotions.style.marginBottom = "12px";
    selectAllEmotions.innerHTML = `<input type="checkbox" ${allEmotionsSelected ? "checked" : ""} /><span>All Sentiments</span>`;

    selectAllEmotions.querySelector("input").addEventListener("change", (e) => {
        state.selectedSentiments = e.target.checked ? [...emotions] : [];
        safeUpdate();
    });
    DOM.sentimentFilters.appendChild(selectAllEmotions);

    emotions.forEach(s => {
        const label = document.createElement("label");
        label.className = "filter-item capitalize";
        label.innerHTML = `<input type="checkbox" ${state.selectedSentiments.includes(s) ? "checked" : ""}/><span>${esc(s.toLowerCase())}</span>`;

        label.querySelector("input").addEventListener("change", () => {
            if (state.selectedSentiments.includes(s)) {
                state.selectedSentiments = state.selectedSentiments.filter(em => em !== s);
            } else {
                state.selectedSentiments.push(s);
            }
            safeUpdate();
        });
        DOM.sentimentFilters.appendChild(label);
    });
}

// Filters articles according to active selections and updates cards, charts, and summary panels
export function renderResults() {
    const filtered = state.allArticles.filter(a =>
    state.selectedSources.includes(a.source) &&
    (Array.isArray(a.sentiment)
    ? a.sentiment.some(s => state.selectedSentiments.includes(s))
    : state.selectedSentiments.includes(a.sentiment))
    );

    if (DOM.headlinesCount) DOM.headlinesCount.textContent = `Headlines (${filtered.length})`;
    if (DOM.headlinesList) DOM.headlinesList.innerHTML = "";

    if (filtered.length === 0) {
        if (DOM.headlinesList) DOM.headlinesList.innerHTML = `<p class="no-results">No articles match your selected filters.</p>`;
        if (DOM.analysisCol) DOM.analysisCol.style.display = "none";
        return;
    }

    if (DOM.analysisCol) DOM.analysisCol.style.display = "flex";
    filtered.forEach(article => DOM.headlinesList.appendChild(buildCard(article)));
    renderCharts(filtered);
    renderCharacterRoles(filtered);
    renderBiases(filtered);
}

// Maps a narrative role string to a valid CSS modifier slug
function roleClass(role) {
    const key = (role || "NEUTRAL").toLowerCase();
    return ["hero", "villain", "victim", "beneficiary", "neutral"].includes(key) ? key : "neutral";
}

// Generates the HTML badge for an article's stance and target
function buildStanceTag(stanceObj) {
    const stance = (stanceObj?.stance || "NEUTRAL").toUpperCase();
    const target = stanceObj?.target || "";
    const attributed = Boolean(stanceObj?.attributed);

    const stanceSlug = ["favor", "against", "neutral"].includes(stance.toLowerCase())
    ? stance.toLowerCase()
    : "neutral";

    const baseTip = tagTooltip("stance", stance);
    const fullTip = attributed
    ? `${baseTip} Attributed to a cited/quoted third party rather than asserted directly by the outlet.`
    : baseTip;

    const targetPart = target ? ` → “${esc(target)}”` : "";
    const citedBadge = attributed ? `<span class="stance-cited-badge">cited</span>` : "";

    return `
    <span class="analysis-tag tag-stance-${stanceSlug}">
    <span class="tooltip-wrapper" data-tooltip="${esc(fullTip)}">
    Stance: ${esc(stance)}${targetPart}
    </span>
    ${citedBadge}
    </span>`;
}

// Formats an ISO timestamp string into local HH:MM time
function formatPublishedTime(isoStr) {
    if (!isoStr) return "";
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return "";
    return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

// Extracts a concise 1-2 word topic label for breaking news drill-down buttons
function buildShortTopicLabel(article) {
    const clean = (s) =>
    String(s || "")
    .replace(/[«»"'“”()[\]:;!?.,]/g, " ")
    .replace(/\s+/g, " ")
    .trim();

    // Prefer a short stance target if available
    const target = clean(article.stance?.target);
    if (target) {
        const targetWords = target.split(" ").filter(Boolean);
        if (targetWords.length >= 1 && targetWords.length <= 2) {
            return targetWords.join(" ");
        }
    }

    // Fall back to the primary narrative character entity
    const roles = article.character_roles || [];
    if (roles.length > 0 && roles[0].entity) {
        const entityWords = clean(roles[0].entity).split(" ").filter(Boolean);
        if (entityWords.length > 0) {
            return entityWords.slice(0, 2).join(" ");
        }
    }

    // Strip breaking-news ticker prefixes and extract up to two non-stopword keywords
    let text = String(article.headline || "")
    .replace(/^(guerra|ultim['’]ora|ultime notizie|breaking news|breaking|diretta|live|aggiornamenti)[\s,.:;-]+/gi, "")
    .trim();
    text = clean(text);

    const stop = new Set([
        "il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "di", "a", "da", "in", "con", "su", "per", "tra", "fra", "e", "o", "che", "ha", "ho", "hai", "hanno",
        "the", "a", "an", "of", "to", "in", "on", "for", "with", "and", "or", "is", "are", "as", "at", "by", "from"
    ]);
    const words = text.split(" ").filter(w => w.length > 1 && !stop.has(w.toLowerCase()));
    if (words.length > 0) {
        return words.slice(0, 2).join(" ");
    }

    return text.split(" ").slice(0, 2).join(" ") || "Topic";
}

// Constructs the DOM element for an individual analyzed headline card
export function buildCard(article) {
    const NEGATIVE_EMOTIONS = new Set(["ANGER", "ANNOYANCE", "DISAPPOINTMENT", "DISAPPROVAL", "DISGUST", "EMBARRASSMENT", "FEAR", "GRIEF", "NERVOUSNESS", "REMORSE", "SADNESS"]);
    const POSITIVE_EMOTIONS = new Set(["ADMIRATION", "AMUSEMENT", "APPROVAL", "CARING", "DESIRE", "EXCITEMENT", "GRATITUDE", "JOY", "LOVE", "OPTIMISM", "PRIDE", "RELIEF"]);

    const primarySentiment = Array.isArray(article.sentiment) ? article.sentiment[0] : article.sentiment;
    const valence = NEGATIVE_EMOTIONS.has(primarySentiment) ? "negative"
    : POSITIVE_EMOTIONS.has(primarySentiment) ? "positive"
    : "neutral";

    const badgeClass = { positive: "badge-positive", negative: "badge-negative", neutral: "badge-neutral" }[valence];
    const icon       = { positive: ICONS.thumbUp, negative: ICONS.thumbDown, neutral: ICONS.meh }[valence];
    const displaySentiment = Array.isArray(article.sentiment) ? article.sentiment.join(" / ") : article.sentiment;

    let headlineHTML = esc(article.headline);
    const roles = article.character_roles || [];

    // Highlight entities inside the headline (longest first to avoid partial overlaps)
    const sortedRoles = [...roles].sort((a, b) => b.entity.length - a.entity.length);
    sortedRoles.forEach(item => {
        const escapedEntity = esc(item.entity);
        if (!escapedEntity) return;
        const regex = new RegExp(`(?<!<[^>]*)\\b(${escapeRegex(escapedEntity)})\\b`, "i");
        const slug = roleClass(item.role);
        headlineHTML = headlineHTML.replace(
            regex,
            `<mark class="headline-highlight headline-highlight-${slug}">$1</mark>`
        );
    });

    const roleTags = roles.map(r => {
        const slug = roleClass(r.role);
        return `
        <span class="actor-tag role-tag-${slug}">
        ${esc(r.entity)}
        <em class="role-badge role-badge-${slug}">
        <span class="tooltip-wrapper" data-tooltip="${esc(tagTooltip('character_role', r.role))}">${esc(r.role)}</span>
        </em>
        </span>`;
    }).join("");

    const rawFocus = article.focuses || article.focus || [];
    const focusList = Array.isArray(rawFocus) ? rawFocus : [rawFocus];
    const focusTags = focusList
    .filter(Boolean)
    .map(f => `<span class="focus-tag"><span class="tooltip-wrapper" data-tooltip="${esc(tagTooltip('focus', f))}">${esc(String(f).replace(/_/g, " "))}</span></span>`)
    .join("");

    const timeStr = state.isBreakingMode ? formatPublishedTime(article.published_at) : "";
    const timeBadge = timeStr
    ? `<span style="font-size: 0.78rem; color: #64748b; margin-left: 6px;">· ${esc(timeStr)}</span>`
    : "";

    const shortLabel = state.isBreakingMode ? buildShortTopicLabel(article) : "";
    const compareBtn = state.isBreakingMode
    ? `<button
    type="button"
    class="compare-coverage-btn"
    data-headline="${esc(article.headline)}"
    data-short-label="${esc(shortLabel)}"
    >Compare coverage ↗</button>`
    : "";

    const urlLine = (article.url || compareBtn)
    ? `<div class="card-url" style="display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;">
    ${article.url ? `<a href="${esc(article.url)}" target="_blank" rel="noopener">Read original article ↗</a>` : "<span></span>"}
    ${compareBtn}
    </div>`
    : "";

    const card = document.createElement("article");
    card.className = "result-card";
    card.innerHTML = `
    <div class="card-top">
    <div class="source-info">
    <div class="source-avatar">${esc(article.source.charAt(0))}</div>
    <span class="source-name">${esc(article.source)}</span>
    ${timeBadge}
    </div>
    <div class="sentiment-badge ${badgeClass}">${icon} ${esc(displaySentiment)}</div>
    </div>
    <h3 class="card-headline">${headlineHTML}</h3>

    <div class="analysis-tags">
    <span class="analysis-tag tag-frame">
    <span class="tooltip-wrapper" data-tooltip="${esc(tagTooltip('frame', article.frame))}">
    Frame: ${esc(String(article.frame).replace(/_/g, " "))}
    </span>
    </span>
    ${buildStanceTag(article.stance)}
    </div>

    <div class="card-meta">
    <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 16px; margin-bottom: 8px; width: 100%;">
    ${roles.length > 0 ? `
        <div class="meta-actors" style="margin: 0; display: inline-flex; align-items: center;">
        ${ICONS.tags}
        <div class="actor-tags" style="display: flex; gap: 6px; flex-wrap: wrap; margin-left: 6px;">
        ${roleTags}
        </div>
        </div>` : ""}

        <div class="meta-biases-colored" style="display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap;">
        <span style="font-size: 12px; font-weight: bold; color: #475569;">Biases:</span>
        <div style="display: inline-flex; gap: 6px; flex-wrap: wrap;">
        ${buildBiasTags(article.biases)}
        </div>
        </div>
        </div>

        ${focusTags ? `<div class="meta-focus"><span class="meta-label">Focus:</span><div class="focus-tags">${focusTags}</div></div>` : ""}
        </div>

        ${urlLine}
        <div class="card-footer">${buildStarRating(article)}</div>
        `;
        return card;
}

// Renders the tone intensity progress bar for an article card
export function buildStarRating(article) {
    const intensity = article.tone_intensity || 1;
    const colors = {
        1: "#10b981",
        2: "#84cc16",
        3: "#f59e0b",
        4: "#f97316",
        5: "#ef4444"
    };

    const barColor = colors[intensity] || "#f59e0b";
    const percentage = (intensity / 5) * 100;

    return `
    <div class="star-rating" style="display: flex; align-items: center; justify-content: space-between; gap: 12px;">
    <span class="rating-label tooltip-wrapper" data-tooltip="${esc(TONE_INTENSITY_TOOLTIP)}" style="white-space: nowrap;">Tone Intensity: ${intensity}/5</span>
    <div style="width: 80px; min-width: 180px; height: 8px; background-color: #e2e8f0; border-radius: 4px; overflow: hidden;">
    <div style="width: ${percentage}%; height: 100%; background-color: ${barColor}; border-radius: 4px;"></div>
    </div>
    </div>`;
}

// Generates color-coded bias chips with severity levels
export function buildBiasTags(biasesObj) {
    if (!biasesObj || Object.keys(biasesObj).length === 0) {
        return '<span style="font-size: 12px; color: #64748b; font-style: italic;">No bias detected</span>';
    }

    return Object.entries(biasesObj).map(([bias, score]) => {
        let intensityLabel = 'Low';
        let color = '#3b82f6';

        if (score === 2) {
            intensityLabel = 'Med';
            color = '#f59e0b';
        } else if (score === 3) {
            intensityLabel = 'High';
            color = '#ef4444';
        }

        return `
        <span class="tooltip-wrapper" data-tooltip="${esc(tagTooltip('bias', bias))}" style="display: inline-flex; align-items: center; padding: 4px 10px; border-radius: 12px; background-color: ${color}15; color: ${color}; font-size: 12px; font-weight: 600; border: 1px solid ${color}30;">
        ${esc(bias)} <span style="opacity: 0.7; margin-left: 4px; font-size: 10px;">(${intensityLabel})</span>
        </span>`;
    }).join('');
}

// Aggregates and renders the top narrative entities and their dominant roles
export function renderCharacterRoles(articles) {
    const entityStats = {};

    articles.forEach(a => (a.character_roles || []).forEach(item => {
        const key = item.entity;
        if (!key) return;
        if (!entityStats[key]) {
            entityStats[key] = { total: 0, roles: {} };
        }
        entityStats[key].total++;
        const r = item.role || "NEUTRAL";
        entityStats[key].roles[r] = (entityStats[key].roles[r] || 0) + 1;
    }));

    const top = Object.entries(entityStats)
    .sort((a, b) => b[1].total - a[1].total)
    .slice(0, 6);

    const listEl = document.getElementById("roles-list");
    if (listEl) {
        listEl.innerHTML = top.length > 0
        ? top.map(([entity, stats]) => {
            const dominantRole = Object.entries(stats.roles)
            .sort((a, b) => b[1] - a[1] || (a[0] === "NEUTRAL" ? 1 : -1))[0][0];
            const slug = roleClass(dominantRole);
            return `
            <div class="actor-chip">
            <span>${esc(entity)}</span>
            <span class="role-badge role-badge-${slug}">${esc(dominantRole)}</span>
            <span class="actor-chip-count">${stats.total}</span>
            </div>`;
        }).join("")
        : `<p style="font-size:.85rem;color:var(--text-400)">No narrative roles identified yet.</p>`;
    }
}

// Aggregates and renders the most frequent biases across filtered articles
export function renderBiases(articles) {
    const counts = {};
    articles.forEach(a => {
        Object.keys(a.biases || {}).forEach(b => {
            counts[b] = (counts[b] || 0) + 1;
        });
    });

    const top = Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6);

    const listEl = document.getElementById("biases-list");
    if (listEl) {
        listEl.innerHTML = top.length > 0
        ? top.map(([bias, count]) => `
        <div class="actor-chip">
        <span>${esc(bias)}</span>
        <span class="actor-chip-count">${count}</span>
        </div>`).join("")
        : `<p style="font-size:.85rem;color:var(--text-400)">No biases detected.</p>`;
    }
}

// Resets the feedback form inputs and active rating state
export function resetFeedbackForm() {
    state.feedbackRating = null;
    const succ = document.getElementById("feedback-success");
    const form = document.getElementById("feedback-form");
    const comm = document.getElementById("feedback-comment");

    if (succ) succ.style.display = "none";
    if (form) form.style.display = "block";
    if (comm) comm.value = "";
    document.querySelectorAll(".rating-buttons button").forEach(b => b.classList.remove("active"));
}
