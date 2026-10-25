"""Custom CSS styles for ResearchLens Streamlit interface."""

RESEARCHLENS_CSS = """
<style>
/* App Header & Title Styling */
.main-header {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    color: #1e293b;
    margin-bottom: 0.2rem;
    font-weight: 700;
    letter-spacing: -0.02em;
}

.main-subtitle {
    color: #64748b;
    font-size: 1.05rem;
    margin-bottom: 1.5rem;
    font-weight: 400;
}

/* Badge tags for pages and element types */
.elem-tag {
    display: inline-block;
    padding: 0.15rem 0.5rem;
    border-radius: 9999px;
    font-size: 0.72rem;
    font-weight: 600;
    margin-right: 0.4rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}

.tag-page {
    background-color: #f1f5f9;
    color: #475569;
    border: 1px solid #cbd5e1;
}

.tag-table {
    background-color: #ecfdf5;
    color: #047857;
    border: 1px solid #a7f3d0;
}

.tag-figure {
    background-color: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #bfdbfe;
}

.tag-formula {
    background-color: #fdf4ff;
    color: #a21caf;
    border: 1px solid #f0abfc;
}

.tag-header {
    background-color: #f8fafc;
    color: #0f172a;
    border: 1px solid #e2e8f0;
}

/* Document Container Card */
.doc-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 1.25rem;
    margin-bottom: 1rem;
    box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.05);
}

/* Metrics Grid styling */
.metric-box {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 0.75rem 1rem;
    text-align: center;
}

.metric-number {
    font-size: 1.5rem;
    font-weight: 700;
    color: #0f172a;
}

.metric-label {
    font-size: 0.8rem;
    color: #64748b;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}

/* Reference block */
.reference-item {
    padding: 0.6rem 0.8rem;
    margin-bottom: 0.4rem;
    background-color: #fafafa;
    border-left: 3px solid #94a3b8;
    font-size: 0.9rem;
    border-radius: 0 4px 4px 0;
}

/* Evidence Card & Retrieval Badges */
.evidence-card {
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-left: 4px solid #3b82f6;
    border-radius: 8px;
    padding: 1rem 1.25rem;
    margin-bottom: 1.25rem;
    box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.06);
    transition: box-shadow 0.2s ease-in-out;
}

.evidence-card:hover {
    box-shadow: 0 4px 12px 0 rgba(0, 0, 0, 0.08);
}

.tag-score {
    background-color: #ecfdf5;
    color: #065f46;
    border: 1px solid #6ee7b7;
    font-weight: 700;
}

.tag-section {
    background-color: #f1f5f9;
    color: #334155;
    border: 1px solid #cbd5e1;
}

.tag-source {
    background-color: #faf5ff;
    color: #6b21a8;
    border: 1px solid #d8b4fe;
}

.evidence-text {
    font-size: 0.96rem;
    line-height: 1.65;
    color: #1e293b;
    margin-top: 0.6rem;
    white-space: pre-wrap;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Georgia, serif;
}

/* Evaluation Badges */
.tag-relevant {
    background-color: #ecfdf5;
    color: #047857;
    border: 1px solid #6ee7b7;
    font-weight: 700;
}

.tag-partially-relevant {
    background-color: #fefce8;
    color: #a16207;
    border: 1px solid #fde047;
    font-weight: 700;
}

.tag-irrelevant {
    background-color: #fef2f2;
    color: #b91c1c;
    border: 1px solid #fca5a5;
    font-weight: 700;
}

.tag-unlabeled {
    background-color: #f8fafc;
    color: #64748b;
    border: 1px solid #cbd5e1;
    font-weight: 600;
}

/* Grounded RAG Q&A Styling */
.rag-answer-box {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-left: 4px solid #2563eb;
    border-radius: 8px;
    padding: 1.25rem 1.5rem;
    margin-top: 0.75rem;
    margin-bottom: 1.25rem;
    box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.04);
}

.rag-answer-text {
    font-size: 0.98rem;
    line-height: 1.68;
    color: #1e293b;
    white-space: pre-wrap;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}

.tag-meta-model {
    background-color: #f1f5f9;
    color: #334155;
    border: 1px solid #cbd5e1;
    font-weight: 600;
}

.tag-citation {
    background-color: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #bfdbfe;
    font-weight: 600;
}

.citation-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-left: 3px solid #3b82f6;
    border-radius: 6px;
    padding: 0.75rem 1rem;
    margin-bottom: 0.6rem;
}

.citation-card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 0.4rem;
    font-size: 0.85rem;
}

.citation-card-text {
    font-size: 0.92rem;
    line-height: 1.55;
    color: #334155;
}

.tag-invalid-citation {
    background-color: #fef2f2;
    color: #b91c1c;
    border: 1px solid #fca5a5;
    font-weight: 600;
}
</style>
"""

