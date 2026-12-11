# Challenges, Levels and Resets

Fryday's engagement engine is separate from the official HR/PMO scores. It never changes an evaluation.

## Role-specific missions

Each mission in the catalog declares a `role_scope`, so a user only receives missions for their role:

| Role | Daily | Weekly | Monthly |
|---|---|---|---|
| Employee | Submit EOD · Post Scrum | EOD 90% · Scrum 90% · Complete 3 tasks | - |
| HR | Clear one HR review | Submit 3 HR evaluations · Review 10 exceptions | Approve a monthly gate |
| PMO / Project Manager | Verify one delivery | Submit 3 PMO evaluations · Verify 5 deliveries · Resolve 2 blockers | Approve a monthly gate |
| Super Admin | One admin action | Run one verified backup · 5 admin actions | Approve a monthly gate |

Mission progress comes from XP events recorded by real actions (EOD, Scrum, reviews, task verification, blocker resolution, evaluations, sign-offs, uploads, backups, admin changes, kudos). Admin actions cover user management, MCP tokens, schedules, log clearing, backups and configuration changes.

## Levels

| Level | Title | XP needed |
|---|---|---|
| 1 | Rookie | 0 |
| 2 | Contributor | 100 |
| 3 | Performer | 250 |
| 4 | Achiever | 500 |
| 5 | Champion | 900 |
| 6 | Legend | 1,500 |
| 7 | Master | 2,400 |
| 8 | Fryday Icon | 3,600 |

XP only goes up: levels and badges never reset.

## Reset cadence (organization timezone)

- **Daily missions** reset at midnight and cover that calendar day.
- **Weekly missions** run Monday to Sunday.
- **Monthly missions** follow the calendar month.
- **Streaks** advance on days with activity and reset after a working day without activity. Weekends, holidays and approved leave are excused.
- Weekly XP for the team leaderboard is calculated from the same Monday-Sunday window.

## When a mission completes

1. The mission XP bonus is added once.
2. Total XP and the level are recalculated.
3. Any newly earned badge is awarded.
4. The team leaderboard reflects the new XP.

The daily XP cap (`challenge_daily_xp_cap`, default 100) limits how much XP one user can earn per day; missions that reach their target still show as completed. All of these values are editable in **Config Center → Challenges**.
