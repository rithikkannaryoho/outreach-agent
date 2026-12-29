import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Patch

COLORS = {"auto": "#dbe7ff", "guard": "#ffe3c2", "human": "#d3f0dc", "store": "#e9e9ee"}
fig, ax = plt.subplots(figsize=(14, 9))
ax.set_xlim(0, 100)
ax.set_ylim(0, 72)
ax.axis("off")


def box(x, y, title, body, kind, w=21, h=14):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2", fc=COLORS[kind], ec="#333", lw=1.2))
    ax.text(x + w / 2, y + h - 1.4, title, ha="center", va="top", fontsize=10, fontweight="bold")
    ax.text(x + w / 2, y + h - 4.4, textwrap.fill(body, 28), ha="center", va="top", fontsize=8)


def arrow(x1, y1, x2, y2):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", lw=1.5, color="#333"))


ax.text(50, 70.5, "Multi-Step Sales Outreach Agent: architecture", ha="center", fontsize=15, fontweight="bold")
# row 1, left to right
box(2, 50, "1. Upload", "Sales rep uploads prospects.csv", "human")
box(27, 50, "2. INPUT GUARD", "Valid CSV only, size and row limits, 5 runs per user per hour", "guard")
box(52, 50, "3. RESEARCH", "3 companies at a time, mock web search tool (READ level)", "auto")
box(77, 50, "4. RESEARCH GUARD", "Attack text in research is quarantined before the model sees it", "guard")
# row 2, right to left
box(77, 28, "5. DRAFTING", "LLM writes subject, body, personalisation points. Pydantic validates, grounding check, 3 attempts", "auto")
box(52, 28, "6. OUTPUT GUARD", "No PII beyond name and business email, no unsupported claims", "guard")
box(27, 28, "7. HUMAN REVIEW", "Approve, Edit and Approve, or Reject with a reason. Every decision stored", "human")
box(2, 28, "8. STATE MACHINE", "DRAFT, APPROVED, SENT. REJECTED is final. Code and database triggers", "guard")
# row 3
box(2, 6, "9. MOCK SENDER", "Only APPROVED emails. Idempotent. Max 20 per sender per day", "auto")
box(27, 6, "10. CRM LOG", "crm_activities: one row per email, linked by run_id", "store")
box(52, 6, "AUDIT LOG + DATABASE", "Every step: run_id, timestamp, step, thought, action, input, observation, tokens. Emails and keys masked. SQLite: runs, research, drafts, decisions, crm_activities", "store", w=46)
for x1, y1, x2, y2 in [(23.4, 57, 26.6, 57), (48.4, 57, 51.6, 57), (73.4, 57, 76.6, 57), (87.5, 50, 87.5, 42.8),
                       (76.6, 35, 73.4, 35), (51.6, 35, 48.4, 35), (26.6, 35, 23.4, 35), (12.5, 28, 12.5, 20.8), (23.4, 13, 26.6, 13)]:
    arrow(x1, y1, x2, y2)
ax.text(50, 24.2, "Every step above writes to the audit log. Nothing is sent without status APPROVED.", ha="center", fontsize=9, style="italic")
ax.legend(handles=[Patch(fc=COLORS[k], ec="#333", label=l) for k, l in
                   (("auto", "Automatic step"), ("guard", "Guard / safety rule"), ("human", "Human"), ("store", "Storage"))],
          loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.02))
fig.savefig("architecture.png", dpi=150, bbox_inches="tight")
print("Saved architecture.png")