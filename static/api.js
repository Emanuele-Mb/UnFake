import { state } from './state.js';
import { DOM, showSkeletons, buildFilters, renderResults, resetFeedbackForm } from './ui.js';

const BREAKING_LABEL_BY_COUNTRY = {
    IT: "⚡ Ultim'ora (IT)",
    US: "⚡ Breaking News (US)",
    GB: "⚡ Breaking News (GB)",
    CA: "⚡ Breaking News (CA)",
    AU: "⚡ Breaking News (AU)",
    FR: "⚡ À la une (FR)",
    DE: "⚡ Eilmeldungen (DE)",
    ES: "⚡ Última hora (ES)",
};

// Normalizes entity-role pairs into a consistent object array
function normalizeCharacterRoles(raw) {
    if (!Array.isArray(raw)) return [];
    return raw
    .map(item => ({
        entity: String(item.entity || item.name || "").trim(),
                  role:   String(item.role || "NEUTRAL").trim().toUpperCase(),
    }))
    .filter(item => item.entity.length > 0);
}

// Standardizes stance payloads from either string or object formats
function normalizeStance(raw) {
    if (raw && typeof raw === "object") {
        return {
            target:     String(raw.target || "").trim(),
            stance:     String(raw.stance || "NEUTRAL").trim().toUpperCase(),
            attributed: Boolean(raw.attributed),
        };
    }
    if (typeof raw === "string" && raw.trim()) {
        return {
            target:     "",
            stance:     raw.trim().toUpperCase(),
            attributed: false,
        };
    }
    return { target: "", stance: "NEUTRAL", attributed: false };
}

// Maps raw backend article objects into the frontend state schema
function mapArticlePayload(a, i) {
    return {
        id:              a.url || String(i),
        headline:        a.title || a.headline || "No Title",
        source:          a.source || "Unknown Source",
        sentiment:       Array.isArray(a.sentiment) ? a.sentiment : [a.sentiment || "NEUTRAL"],
        character_roles: normalizeCharacterRoles(a.character_roles || a.actors || []),
        frame:           a.frame || "OTHER",
        biases:          a.biases || {},
        focuses:         a.focuses || a.focus || [],
        stance:          normalizeStance(a.stance),
        tone_intensity:  a.tone_intensity || 1,
        firstWord:       a.firstWord || a.key_phrase || "",
        url:             a.url || null,
        published_at:    a.published_at || null,
        description:     a.description || "",
    };
}

// Populates global state with mapped articles and initializes active filters
function applyArticlesToState(articles) {
    state.allArticles = (articles || []).map(mapArticlePayload);
    state.selectedSources = [...new Set(state.allArticles.map(a => a.source))];

    const emotionsSet = new Set();
    state.allArticles.forEach(a => {
        if (Array.isArray(a.sentiment)) {
            a.sentiment.forEach(emo => emotionsSet.add(emo));
        } else {
            emotionsSet.add(a.sentiment);
        }
    });
    state.selectedSentiments = [...emotionsSet];
}

// Keeps main and inline country/engine dropdowns synchronized
function syncSelectors(country, engine) {
    const mainEngine = document.getElementById("main-engine-select");
    const inlineEngine = document.getElementById("inline-engine-select");
    if (mainEngine) mainEngine.value = engine;
    if (inlineEngine) inlineEngine.value = engine;

    const inlineCountry = document.getElementById("inline-country-select");
    const mainCountry = document.getElementById("main-country-select");
    if (inlineCountry) inlineCountry.value = country;
    if (mainCountry) mainCountry.value = country;

    updateBreakingButtonLabels(country);
}

// Updates breaking news button text based on the selected country
function updateBreakingButtonLabels(country) {
    const label = BREAKING_LABEL_BY_COUNTRY[country] || `⚡ Breaking News (${country})`;
    const mainBtn = document.getElementById("main-breaking-btn");
    const inlineBtn = document.getElementById("inline-breaking-btn");
    if (mainBtn) mainBtn.textContent = label;
    if (inlineBtn) inlineBtn.textContent = label;
}

// Executes a search query against the backend and renders results
export async function handleSearch(query, country = "US", engine = "duckduckgo", displayLabel = null) {
    if (!query.trim()) return;

    syncSelectors(country, engine);

    const shownText = (displayLabel && displayLabel.trim()) ? displayLabel.trim() : query.trim();

    state.isBreakingMode = false;
    state.currentQuery   = shownText;
    state.feedbackRating = null;

    // Switch view from hero search to results dashboard
    const trendingSection = document.getElementById("trending-section");
    if (trendingSection) trendingSection.style.display      = "none";
    if (DOM.searchSection) DOM.searchSection.style.display  = "none";
    if (DOM.resultsSection) DOM.resultsSection.style.display = "block";
    if (DOM.queryLabel) {
        DOM.queryLabel.textContent = `"${shownText}"`;
        DOM.queryLabel.title       = query;
    }
    if (DOM.inlineSearchInput) {
        DOM.inlineSearchInput.value = shownText;
        DOM.inlineSearchInput.title = query;
    }

    if (DOM.errorMsg) DOM.errorMsg.style.display = "none";
    if (DOM.feedbackSection) DOM.feedbackSection.style.display = "none";

    showSkeletons();

    try {
        const res = await fetch("/search", {
            method:  "POST",
            headers: { "Content-Type": "application/json" },
            body:    JSON.stringify({ event: query, country: country, engine: engine }),
        });

        if (!res.ok) throw new Error("Search failed");

        const data = await res.json();
        applyArticlesToState(data.articles);

        buildFilters();
        renderResults();
        if (DOM.feedbackSection) DOM.feedbackSection.style.display = "block";
        resetFeedbackForm();

    } catch (err) {
        console.error("Search Error:", err);
        if (DOM.errorMsg) {
            DOM.errorMsg.textContent = "An error occurred during the search. Please try again.";
            DOM.errorMsg.style.display = "block";
        }
        if (DOM.headlinesList) DOM.headlinesList.innerHTML = "";
        if (DOM.analysisCol) DOM.analysisCol.style.display = "none";
    }
}

// Fetches and displays breaking news headlines for the chosen country
export async function handleBreakingNews(country = "US", engine = "duckduckgo", forceRefresh = false) {
    syncSelectors(country, engine);

    const label = BREAKING_LABEL_BY_COUNTRY[country] || `⚡ Breaking News (${country})`;
    state.isBreakingMode = true;
    state.currentQuery   = `Breaking News (${country})`;
    state.feedbackRating = null;

    const trendingSection = document.getElementById("trending-section");
    if (trendingSection) trendingSection.style.display       = "none";
    if (DOM.searchSection) DOM.searchSection.style.display   = "none";
    if (DOM.resultsSection) DOM.resultsSection.style.display = "block";
    if (DOM.queryLabel) {
        DOM.queryLabel.textContent = label.replace(/^⚡\s*/, "");
        DOM.queryLabel.title       = "";
    }
    if (DOM.inlineSearchInput) {
        DOM.inlineSearchInput.value = "";
        DOM.inlineSearchInput.title = "";
    }

    if (DOM.errorMsg) DOM.errorMsg.style.display = "none";
    if (DOM.feedbackSection) DOM.feedbackSection.style.display = "none";

    showSkeletons();

    try {
        const res = await fetch("/breaking", {
            method:  "POST",
            headers: { "Content-Type": "application/json" },
            body:    JSON.stringify({ country: country, engine: engine, refresh: forceRefresh }),
        });

        if (!res.ok) throw new Error("Breaking news fetch failed");

        const data = await res.json();
        applyArticlesToState(data.articles);

        buildFilters();
        renderResults();
        if (DOM.feedbackSection) DOM.feedbackSection.style.display = "block";
        resetFeedbackForm();

    } catch (err) {
        console.error("Breaking News Error:", err);
        if (DOM.errorMsg) {
            DOM.errorMsg.textContent = "Unable to load breaking news right now. Please try again.";
            DOM.errorMsg.style.display = "block";
        }
        if (DOM.headlinesList) DOM.headlinesList.innerHTML = "";
        if (DOM.analysisCol) DOM.analysisCol.style.display = "none";
    }
}

// Loads popular searched topics from analytics data and renders clickable chips
export async function loadTrending() {
    try {
        const res = await fetch("/api/analytics-data");
        if (!res.ok) return;
        const data = await res.json();

        const stats  = data.topic_stats || [];
        const sorted = [...stats].sort((a, b) => (b.count || 0) - (a.count || 0)).slice(0, 6);
        const list   = document.getElementById("trending-list");
        if (!list || sorted.length === 0) return;

        list.innerHTML = "";
        sorted.forEach(t => {
            const chip = document.createElement("button");
            chip.className   = "trending-chip";
            chip.textContent = t.event_query;
            chip.addEventListener("click", () => {
                const country = document.getElementById("main-country-select")?.value || "US";
                const engine = document.getElementById("main-engine-select")?.value || "duckduckgo";
                handleSearch(t.event_query, country, engine);
            });
            list.appendChild(chip);
        });
    } catch (e) {
        // Ignore errors when analytics service is unavailable
    }
}

// Binds UI event listeners for breaking news buttons and coverage drill-downs
function initBreakingNewsBindings() {
    const mainCountry = document.getElementById("main-country-select");
    const mainEngine = document.getElementById("main-engine-select");
    const inlineCountry = document.getElementById("inline-country-select");
    const inlineEngine = document.getElementById("inline-engine-select");

    if (mainCountry) {
        updateBreakingButtonLabels(mainCountry.value);
        mainCountry.addEventListener("change", () => updateBreakingButtonLabels(mainCountry.value));
    }
    if (inlineCountry) {
        inlineCountry.addEventListener("change", () => updateBreakingButtonLabels(inlineCountry.value));
    }

    const mainBreakingBtn = document.getElementById("main-breaking-btn");
    if (mainBreakingBtn) {
        mainBreakingBtn.addEventListener("click", () => {
            const country = mainCountry?.value || "US";
            const engine = mainEngine?.value || "duckduckgo";
            handleBreakingNews(country, engine);
        });
    }

    const inlineBreakingBtn = document.getElementById("inline-breaking-btn");
    if (inlineBreakingBtn) {
        inlineBreakingBtn.addEventListener("click", () => {
            const country = inlineCountry?.value || mainCountry?.value || "US";
            const engine = inlineEngine?.value || mainEngine?.value || "duckduckgo";
            handleBreakingNews(country, engine);
        });
    }

    // Handle drill-down from breaking news cards using full headline query with concise display label
    document.addEventListener("click", (e) => {
        const btn = e.target.closest(".compare-coverage-btn");
        if (!btn) return;
        const headline = btn.dataset.headline || "";
        const shortLabel = btn.dataset.shortLabel || "";
        if (!headline) return;
        const country = inlineCountry?.value || mainCountry?.value || "US";
        const engine = inlineEngine?.value || mainEngine?.value || "duckduckgo";
        handleSearch(headline, country, engine, shortLabel);
    });
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initBreakingNewsBindings);
} else {
    initBreakingNewsBindings();
}
