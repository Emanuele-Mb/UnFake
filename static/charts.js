import { state } from './state.js';

export function renderCharts(articles) {
    const primaryEmotionCounts = {};
    const secondaryEmotionCounts = {};

    articles.forEach(a => {
        let primary = "Unknown";
        let secondary = null;

        if (Array.isArray(a.sentiment)) {
            primary = (a.sentiment[0] || "Unknown").trim();
            if (a.sentiment.length > 1) {
                secondary = a.sentiment[1].trim();
            }
        } else {
            primary = (a.sentiment || "Unknown").trim();
        }

        primaryEmotionCounts[primary] = (primaryEmotionCounts[primary] || 0) + 1;
        if (secondary) {
            secondaryEmotionCounts[secondary] = (secondaryEmotionCounts[secondary] || 0) + 1;
        }
    });

    const emotionColorPalette = [
        "#4f46e5", "#10b981", "#f59e0b", "#f43f5e", "#64748b",
        "#8b5cf6", "#06b6d4", "#ec4899", "#84cc16", "#f97316"
    ];

    const primaryLabels = Object.keys(primaryEmotionCounts);
    const primaryColors = primaryLabels.map((_, i) => emotionColorPalette[i % emotionColorPalette.length]);

    if (state.pieChart) state.pieChart.destroy();
    const pieCanvas = document.getElementById("pie-chart");
    if (pieCanvas) {
        state.pieChart = new Chart(pieCanvas, {
            type: "doughnut",
            data: {
                labels: primaryLabels,
                datasets: [{ data: Object.values(primaryEmotionCounts), backgroundColor: primaryColors, borderWidth: 0, hoverOffset: 6 }],
            },
            options: {
                responsive: true, maintainAspectRatio: false, cutout: "65%",
                plugins: {
                    legend: {
                        position: "bottom", align: "start",
                        labels: { usePointStyle: true, pointStyle: "circle", padding: 16, font: { family: "'DM Sans'", size: 12 }, color: "#717182" },
                    },
                },
            },
        });
    }

    const secondaryLabels = Object.keys(secondaryEmotionCounts);
    const secondaryColors = secondaryLabels.map((_, i) => emotionColorPalette[(i + 3) % emotionColorPalette.length]);

    if (state.secondaryEmotionChart) state.secondaryEmotionChart.destroy();
    const secCanvas = document.getElementById("secondary-emotion-chart");
    if (secCanvas && secondaryLabels.length > 0) {
        state.secondaryEmotionChart = new Chart(secCanvas, {
            type: "doughnut",
            data: {
                labels: secondaryLabels,
                datasets: [{ data: Object.values(secondaryEmotionCounts), backgroundColor: secondaryColors, borderWidth: 0, hoverOffset: 6 }],
            },
            options: {
                responsive: true, maintainAspectRatio: false, cutout: "65%",
                plugins: {
                    legend: {
                        position: "bottom", align: "start",
                        labels: { usePointStyle: true, pointStyle: "circle", padding: 16, font: { family: "'DM Sans'", size: 12 }, color: "#717182" },
                    },
                },
            },
        });
    }

    // --- Stance Distribution (FAVOR / AGAINST / NEUTRAL) ---
    const stanceCounts = { FAVOR: 0, AGAINST: 0, NEUTRAL: 0 };
    const stanceAttributed = { FAVOR: 0, AGAINST: 0, NEUTRAL: 0 };

    articles.forEach(a => {
        const s = (a.stance?.stance || "NEUTRAL").toUpperCase();
        const key = stanceCounts[s] !== undefined ? s : "NEUTRAL";
        stanceCounts[key]++;
        if (a.stance?.attributed) {
            stanceAttributed[key]++;
        }
    });

    const stanceOrder = ["FAVOR", "AGAINST", "NEUTRAL"].filter(k => stanceCounts[k] > 0);
    const stanceColorMap = {
        FAVOR:   "#10b981",
        AGAINST: "#ef4444",
        NEUTRAL: "#94a3b8",
    };

    if (state.stanceChart) state.stanceChart.destroy();
    const stanceCanvas = document.getElementById("stance-chart");
    if (stanceCanvas && stanceOrder.length > 0) {
        state.stanceChart = new Chart(stanceCanvas, {
            type: "doughnut",
            data: {
                labels: stanceOrder,
                datasets: [{
                    data: stanceOrder.map(k => stanceCounts[k]),
                                      backgroundColor: stanceOrder.map(k => stanceColorMap[k]),
                                      borderWidth: 0,
                                      hoverOffset: 6,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "65%",
                plugins: {
                    legend: {
                        position: "bottom",
                        align: "center",
                        labels: { usePointStyle: true, pointStyle: "circle", padding: 16, font: { family: "'DM Sans'", size: 12 }, color: "#717182" },
                    },
                    tooltip: {
                        callbacks: {
                            label(ctx) {
                                const key = ctx.label;
                                const total = ctx.parsed;
                                const cited = stanceAttributed[key] || 0;
                                if (key !== "NEUTRAL" && cited > 0) {
                                    return ` ${key}: ${total} (${total - cited} direct, ${cited} cited)`;
                                }
                                return ` ${key}: ${total}`;
                            },
                        },
                    },
                },
            },
        });
    }

    // --- Tone Intensity Bar Chart ---
    const intensityCounts = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
    articles.forEach(a => {
        const intensity = a.tone_intensity || 1;
        if (intensityCounts[intensity] !== undefined) {
            intensityCounts[intensity]++;
        }
    });

    const intensityColors = ["#10b981", "#84cc16", "#f59e0b", "#f97316", "#ef4444"];

    if (state.barChart) state.barChart.destroy();
    const barCanvas = document.getElementById("bar-chart");
    if (barCanvas) {
        state.barChart = new Chart(barCanvas, {
            type: "bar",
            data: {
                labels: ["1", "2", "3", "4", "5"],
                datasets: [{
                    label: "Articles",
                    data: [
                        intensityCounts[1],
                        intensityCounts[2],
                        intensityCounts[3],
                        intensityCounts[4],
                        intensityCounts[5],
                    ],
                    backgroundColor: intensityColors,
                    borderRadius: 5,
                    barThickness: 28,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: {
                        grid: { display: false },
                        border: { display: false },
                        ticks: { font: { family: "'DM Sans'", size: 11 }, color: "#717182" },
                    },
                    y: {
                        grid: { color: "#f0f0f2" },
                        border: { display: false },
                        ticks: { precision: 0, font: { family: "'DM Sans'", size: 11 }, color: "#717182" },
                    },
                },
            },
        });
    }
}
