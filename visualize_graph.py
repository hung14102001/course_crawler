import json
import os
import numpy as np
import networkx as nx
import matplotlib.pyplot as plt
from pyvis.network import Network
from database import Database
from config import DB_NAME, GOLD_COLLECTION


COLOR_MAP = {
    "coursera": "#2A75D3",
    "mit": "#A31F34",
    "stanford": "#B83A4B",
    "harvard": "#1E88E5",
    "unknown": "#757575"
}


def otsu_threshold(scores: np.ndarray) -> float:
    if len(scores) == 0:
        return 0.5
    counts, bin_edges = np.histogram(scores, bins=100, range=(0.0, 1.0))
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2.0
    weight1 = np.cumsum(counts)
    weight2 = np.cumsum(counts[::-1])[::-1]
    mean1 = np.cumsum(counts * bin_centers) / np.maximum(weight1, 1)
    mean2 = (np.cumsum((counts * bin_centers)[::-1]) / np.maximum(weight2[::-1], 1))[::-1]
    variance = weight1[:-1] * weight2[1:] * (mean1[:-1] - mean2[1:]) ** 2
    idx = np.argmax(variance)
    return float(bin_centers[idx])


def generate_distribution_chart(scores: np.ndarray, threshold: float, output_path: str):
    plt.figure(figsize=(10, 5), dpi=150)
    plt.style.use('seaborn-v0_8-whitegrid' if 'seaborn-v0_8-whitegrid' in plt.style.available else 'default')
    
    n, bins, patches = plt.hist(scores, bins=40, color='#3498db', alpha=0.7, edgecolor='black', linewidth=0.8)
    
    # Highlight bars above threshold
    for i in range(len(patches)):
        if bins[i] >= threshold:
            patches[i].set_facecolor('#e74c3c')

    plt.axvline(threshold, color='#c0392b', linestyle='--', linewidth=2.5, label=f'Otsu Threshold (τ = {threshold:.4f})')
    
    plt.title("Phân bố Điểm Tương đồng Môn học & Ngưỡng Tự động (Otsu Threshold)", fontsize=13, fontweight='bold', pad=12)
    plt.xlabel("Điểm Tương đồng Tổng hợp S(i, j)", fontsize=11, labelpad=8)
    plt.ylabel("Số lượng Cặp Môn học", fontsize=11, labelpad=8)
    plt.legend(fontsize=10, loc='upper right')
    plt.grid(True, linestyle=':', alpha=0.6)
    
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()
    print(f"-> Đã xuất biểu đồ phân bố điểm số: {output_path}")


def generate_interactive_pyvis_graph(G: nx.Graph, threshold: float, output_html: str):
    net = Network(height="650px", width="100%", bgcolor="#0f172a", font_color="#f8fafc", directed=False)
    net.force_atlas_2based(gravity=-50, central_gravity=0.01, spring_length=100, spring_strength=0.08)

    for node in G.nodes(data=True):
        node_id = node[0]
        platform = node[1].get("platform", "unknown")
        color = COLOR_MAP.get(platform, COLOR_MAP["unknown"])
        net.add_node(
            node_id,
            label=node_id[:35] + ("..." if len(node_id) > 35 else ""),
            title=f"<b>{node_id}</b><br/>Platform: {platform.upper()}",
            color=color,
            size=22
        )

    for edge in G.edges(data=True):
        u, v, d = edge
        weight = d.get("weight", 0.5)
        net.add_edge(
            u, v,
            value=float(weight),
            title=f"Độ tương đồng: {weight:.4f}",
            color=f"rgba(56, 189, 248, {max(0.3, weight)})"
        )

    net.write_html(output_html)
    print(f"-> Đã xuất mạng lưới đồ thị tương tác: {output_html}")


def generate_master_dashboard(pairs: list, auto_tau: float, components: list, html_out: str, pyvis_file: str, chart_file: str):
    clusters_html = ""
    for idx, comp in enumerate(components[:15], 1):
        items_html = "".join(f"<li style='margin-bottom: 4px;'><b>[{c.split('(')[-1][:-1].upper()}]</b> {c.rsplit(' (', 1)[0]}</li>" for c in comp)
        clusters_html += f"""
        <div class="cluster-card">
            <div class="cluster-header">Cụm #{idx} — {len(comp)} môn học trùng lặp</div>
            <ul>{items_html}</ul>
        </div>
        """

    dashboard_content = f"""<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Trực quan hoá Phân cụm Đồ thị Trùng lặp Môn học</title>
    <style>
        body {{
            font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
            background-color: #0b0f19;
            color: #f1f5f9;
            margin: 0;
            padding: 24px;
        }}
        .header {{
            text-align: center;
            margin-bottom: 24px;
        }}
        .header h1 {{
            color: #38bdf8;
            font-size: 26px;
            margin: 0 0 8px 0;
        }}
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 16px;
            margin-bottom: 24px;
        }}
        .stat-card {{
            background: #1e293b;
            border: 1px solid #334155;
            border-radius: 12px;
            padding: 16px;
            text-align: center;
        }}
        .stat-value {{
            font-size: 28px;
            font-weight: bold;
            color: #38bdf8;
        }}
        .stat-label {{
            font-size: 13px;
            color: #94a3b8;
            margin-top: 4px;
        }}
        .section-title {{
            font-size: 18px;
            color: #f8fafc;
            margin: 24px 0 12px 0;
            border-left: 4px solid #38bdf8;
            padding-left: 10px;
        }}
        .viz-container {{
            display: grid;
            grid-template-columns: 2fr 1fr;
            gap: 20px;
            margin-bottom: 24px;
        }}
        @media (max-width: 1024px) {{
            .viz-container {{ grid-template-columns: 1fr; }}
        }}
        .graph-frame {{
            background: #0f172a;
            border: 1px solid #334155;
            border-radius: 12px;
            height: 600px;
            overflow: hidden;
        }}
        .chart-box {{
            background: #1e293b;
            border: 1px solid #334155;
            border-radius: 12px;
            padding: 12px;
            display: flex;
            align-items: center;
            justify-content: center;
        }}
        .chart-box img {{
            width: 100%;
            border-radius: 8px;
        }}
        .clusters-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
            gap: 16px;
        }}
        .cluster-card {{
            background: #1e293b;
            border: 1px solid #334155;
            border-radius: 10px;
            padding: 16px;
        }}
        .cluster-header {{
            font-weight: bold;
            color: #38bdf8;
            margin-bottom: 10px;
            font-size: 15px;
            border-bottom: 1px solid #334155;
            padding-bottom: 6px;
        }}
        ul {{
            margin: 0;
            padding-left: 18px;
            font-size: 13.5px;
            line-height: 1.5;
            color: #cbd5e1;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>Báo cáo Trực quan hoá Phân cụm Đồ thị Trùng lặp Môn học</h1>
        <p style="color: #94a3b8; margin: 0;">Tự động dò ngưỡng Otsu & Phân cụm đồ thị liên thông (Connected Components)</p>
    </div>

    <div class="stats-grid">
        <div class="stat-card">
            <div class="stat-value">{len(pairs)}</div>
            <div class="stat-label">Tổng số cặp so sánh</div>
        </div>
        <div class="stat-card">
            <div class="stat-value" style="color: #f43f5e;">{auto_tau:.4f}</div>
            <div class="stat-label">Ngưỡng tự động τ (Otsu)</div>
        </div>
        <div class="stat-card">
            <div class="stat-value" style="color: #10b981;">{len(components)}</div>
            <div class="stat-label">Cụm môn học trùng lặp</div>
        </div>
    </div>

    <div class="section-title">Trực quan hoá Đồ thị Mạng lưới & Phân bố Điểm số</div>
    <div class="viz-container">
        <div class="graph-frame">
            <iframe src="{os.path.basename(pyvis_file)}" width="100%" height="100%" frameborder="0"></iframe>
        </div>
        <div class="chart-box">
            <img src="{os.path.basename(chart_file)}" alt="Histogram Score Distribution" />
        </div>
    </div>

    <div class="section-title">Danh sách Các Cụm Môn học Trùng lặp Phát hiện được</div>
    <div class="clusters-grid">
        {clusters_html}
    </div>
</body>
</html>
"""
    with open(html_out, "w", encoding="utf-8") as f:
        f.write(dashboard_content)
    print(f"-> Đã xuất Báo cáo Dashboard tổng hợp: {html_out}")


def main():
    os.makedirs("data/raw", exist_ok=True)
    db = Database(db_name=DB_NAME)
    gold_coll = db.get_collection(GOLD_COLLECTION)
    pairs = list(gold_coll.find({}))
    if not pairs:
        with open("data/raw/similarity_report.json", "r", encoding="utf-8") as f:
            pairs = json.load(f)["top_similarity_pairs"]

    scores = np.array([p["final_score"] for p in pairs])
    auto_tau = otsu_threshold(scores)

    G = nx.Graph()
    for pair in pairs:
        s = pair["final_score"]
        if s >= auto_tau:
            n1 = pair["course_title_1"] + f" ({pair['source_1']})"
            n2 = pair["course_title_2"] + f" ({pair['source_2']})"
            G.add_node(n1, platform=pair['source_1'])
            G.add_node(n2, platform=pair['source_2'])
            G.add_edge(n1, n2, weight=s)

    components = [c for c in nx.connected_components(G) if len(c) > 1]
    components.sort(key=len, reverse=True)

    chart_file = "data/raw/score_distribution.png"
    pyvis_file = "data/raw/graph_network.html"
    master_dashboard = "data/raw/course_similarity_dashboard.html"

    generate_distribution_chart(scores, auto_tau, chart_file)
    generate_interactive_pyvis_graph(G, auto_tau, pyvis_file)
    generate_master_dashboard(pairs, auto_tau, components, master_dashboard, pyvis_file, chart_file)

    print("\n================ TRỰC QUAN HOÁ HOÀN TẤT ================")
    print(f"Mở file dashboard trên trình duyệt: file://{os.path.abspath(master_dashboard)}")


if __name__ == "__main__":
    main()
