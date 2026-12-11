import { apiFetch } from "../api.js";
import {
  emptyState,
  errorState,
  esc,
  skeletonHtml,
  statusBadge,
  todayIso,
  toast,
  withLoader,
} from "../core.js";

export async function renderMyEodView(container) {
  let rows = [];

  async function load() {
    container.innerHTML = skeletonHtml(3);
    try {
      rows = await apiFetch("/api/uploads/eod");
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function render() {
    container.innerHTML = `
      <div class="grid-2">
        <div class="glass card-pad">
          <h3>Submit EOD</h3>
          <p class="mu" style="font-size:12.5px;margin-top:0;">Your EOD is linked directly to your employee profile.</p>
          <form id="my-eod-form" class="form-stack">
            <div class="form-row">
              <div class="form-group">
                <label>EOD Date</label>
                <input name="eod_date" type="date" required value="${todayIso()}" />
              </div>
              <div class="form-group">
                <label>Hours Logged</label>
                <input name="hours_logged" type="number" step="0.5" min="0" max="24" placeholder="8.0" />
              </div>
            </div>
            <div class="form-group">
              <label>Completed Tasks *</label>
              <textarea name="completed_tasks" rows="3" required minlength="2" placeholder="What did you complete today?"></textarea>
            </div>
            <div class="form-group">
              <label>Pending Tasks</label>
              <textarea name="pending_tasks" rows="2" placeholder="What is still pending?"></textarea>
            </div>
            <div class="form-group">
              <label>Planned Next</label>
              <textarea name="planned_next" rows="2" placeholder="Tomorrow's priorities"></textarea>
            </div>
            <div class="form-group">
              <label>Blockers (if any)</label>
              <input name="blockers" type="text" placeholder="Leave blank if none" />
            </div>
            <button class="btn pri" type="submit">Submit EOD</button>
          </form>
        </div>

        <div class="glass card-pad">
          <h3>My Recent EODs (${rows.length})</h3>
          <div class="tw">
            ${
              rows.length
                ? `<table>
                    <thead><tr><th>Date</th><th>Hours</th><th>Completed</th><th>Review</th></tr></thead>
                    <tbody>
                      ${rows
                        .slice(0, 12)
                        .map(
                          (r) => `<tr>
                            <td><strong>${esc(r.eod_date)}</strong></td>
                            <td>${esc(r.hours_logged ?? "-")}</td>
                            <td>${esc((r.completed_tasks || "-").slice(0, 70))}${(r.completed_tasks || "").length > 70 ? "…" : ""}</td>
                            <td>${statusBadge(r.review_status)}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState("No EOD submitted yet.")
            }
          </div>
        </div>
      </div>`;

    document.getElementById("my-eod-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        const res = await withLoader(() =>
          apiFetch("/api/uploads/eod-single", {
            method: "POST",
            body: {
              eod_date: fd.get("eod_date"),
              hours_logged: fd.get("hours_logged") ? Number(fd.get("hours_logged")) : null,
              completed_tasks: fd.get("completed_tasks"),
              pending_tasks: fd.get("pending_tasks") || null,
              planned_next: fd.get("planned_next") || null,
              blockers: fd.get("blockers") || null,
            },
          })
        );
        if (res?.queued) {
          toast("EOD saved offline. It will sync automatically when you reconnect.", "wr");
          return;
        }
        toast("EOD submitted cleanly.", "ok");
        await load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  await load();
}
