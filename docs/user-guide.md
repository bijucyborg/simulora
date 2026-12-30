# Simulora End-User Guide

Welcome to **Simulora** — chat-first operations planning and discrete-event simulation built for shift leads, warehouse supervisors, and logistics planners.

Describe a planning problem in plain language, upload a spreadsheet, or pull live orders and stock from your business systems. Simulora builds a plan that obeys every rule, stress-tests it across hundreds of simulated runs with real-world disruptions, and shows you—honestly and transparently—how likely it is to hold.

---

## Table of Contents

1. [How Simulora Works (No Black Boxes)](#1-how-simulora-works-no-black-boxes)
2. [Signing In, Workspaces & Roles](#2-signing-in-workspaces--roles)
3. [Quickstart: Open a Worked Example](#3-quickstart-open-a-worked-example)
4. [Planning with the Chat Assistant](#4-planning-with-the-chat-assistant)
5. [Bringing Your Own Data (Files & Live Systems)](#5-bringing-your-own-data-files--live-systems)
6. [Working with Shift Plans](#6-working-with-shift-plans)
7. [Working with Load Plans & the 3D Viewer](#7-working-with-load-plans--the-3d-viewer)
8. [Editing Assumptions & Comparing Versions](#8-editing-assumptions--comparing-versions)
9. [Checking, Repeating & Auditing a Plan](#9-checking-repeating--auditing-a-plan)
10. [Exporting Plans to Excel](#10-exporting-plans-to-excel)
11. [Frequently Asked Questions](#11-frequently-asked-questions)

---

## 1. How Simulora Works (No Black Boxes)

Simulora separates **conversation** from **calculation**:

- **The AI assistant never creates a schedule or guesses numbers.** It translates your plain-language request into structured, visible assumptions, runs the planning engine, and explains the results.
- **Google OR-Tools** searches for the best plan across all constraints (skills, shifts, stations, due dates, pallet dimensions, container payloads, and departures).
- **SimPy** replays that plan hundreds of times with realistic chaos—unexpected absences, late deliveries, and variable task times—to calculate the true probability that every order finishes on time.
- **An independent verifier** (sharing zero code with the solver) checks every single rule. A plan that breaks a rule is never shown to you.
- **Every assumption is editable, and nothing is ever overwritten.** Changing any number creates a new version so you can compare before and after side by side.

---

## 2. Signing In, Workspaces & Roles

### Accepting an Invitation
Simulora does not require a mail server. Your workspace Admin creates a one-time invitation link (valid for **7 days**) and shares it with you.

1. Open the invitation link in your browser.
2. Create your account with your name, email, and a password (at least 12 characters)—or sign in with your **Company account** (SSO) if your organisation has enabled it.
3. You land directly in the invited team workspace.

### Personal vs. Team Workspaces
Every user automatically has:
- **A Personal workspace** (`(only you)`) — private to you. Nobody else can open it, not even the owner of the installation.
- **Team workspaces** — shared with colleagues for a site, shift team, or customer. Plans, chats, connected systems, and AI model settings stay strictly isolated inside each workspace.

Use the **workspace switcher** at the top of the left sidebar to switch between workspaces.

### Workspace Roles

| Role | View & Export Plans | Chat, Plan & Upload Files | Connect Business Systems | Manage Members & AI Model |
| :--- | :---: | :---: | :---: | :---: |
| **Viewer** | ✅ | — | — | — |
| **Planner** | ✅ | ✅ | — | — |
| **Integrator** | ✅ | Upload only | ✅ | — |
| **Admin** | ✅ | ✅ | ✅ | ✅ |

> **Tip:** If you are a **Viewer** and want to create or modify plans, ask a workspace Admin to change your role to **Planner**.

---

## 3. Quickstart: Open a Worked Example

You can explore Simulora immediately—even before an AI model is configured—using the built-in worked examples on the home screen:

1. Click **New plan** in the left sidebar.
2. Under **Or open a worked example**, choose either:
   - **Shift planning** — assigns multi-skilled workers across shifts and work stations to complete kit orders on time while managing component stock and absences.
   - **Load planning** — packs cartons onto pallets, stacks pallets into containers (with 3D visualization), and books road/rail/sea departures to meet destination deadlines.
3. Click **Open example**. Simulora opens a complete plan where you can inspect the schedule, tweak assumptions, view the 3D load, and download Excel.

*(All worked examples use invented data.)*

---

## 4. Planning with the Chat Assistant

If your workspace Admin has configured an AI model, you can describe any scenario in plain language right from the home screen or inside an existing conversation.

### Example Prompts
- *"We have 6 packers and need 400 kits by Friday. Who should work when?"*
- *"What if two people are off sick all week?"*
- *"The play kit order goes up by 20%. Can we still make Friday?"*
- *"What happens if the Tuesday rail departure is cancelled?"*
- *"Can we pack next week's orders with the parts and people we have? Check our systems."*

### Built-In Honesty & Guardrails

Simulora actively protects you from AI guesswork:

- **Assumed values are flagged automatically:** If you did not specify a number (such as hourly wage, break duration, or station capacity) and the assistant filled in a default, a callout appears directly under the reply:
  > **Nobody gave me these values, so I filled them in**
  Every assumed value is also highlighted under **What it assumes**, where you can correct it in seconds.
- **No invented people:** Simulora will not fabricate employee names. If you give a headcount without names, it asks you how you want to proceed before using numbered placeholders.
- **Number grounding check:** Every number in the assistant's reply is checked against your messages and the verified solver output. If a figure did not come from a tool result, Simulora flags it with a red warning banner.
- **Under the hood:** Expand **Under the hood** beneath any assistant message to read the exact sequence of actions Simulora performed with your data. These lines are written by the software itself, never by the AI model.

---

## 5. Bringing Your Own Data (Files & Live Systems)

### Option A: Attach a Document, Excel, or CSV File Directly in Chat
1. In any chat box (on the start screen or inside an ongoing conversation), click **Attach file** or drag and drop one or more **PDF** (`.pdf`), **Word** (`.docx`), **Markdown** (`.md`), **Excel** (`.xlsx`, `.xlsm`), or **CSV/TSV** files directly into the message box.
2. Attached files appear as chips above your message. Add your question (or click **Send** immediately):
   - For **PDF / Word / Markdown case studies or SOPs**, Simulora reads the document's pages and tables, extracts stages, cycle times, routes, rework rates, and proposals, and builds an interactive **Process & queue simulation** (or shift/load plan) you can scrub, tweak, and compare.
   - For **Excel / CSV spreadsheets**, the assistant inspects the columns, explains what it matched, and asks you to confirm before building the plan.
3. Attaching a newer file with the **same filename** replaces the old data so future plans immediately pick up fresh numbers. (You can view or remove previously uploaded files under **Your systems**.)

### Option B: Plan from Connected Business Systems
Integrators and Admins can connect live systems under **Your systems**:
- **Odoo ERP** (orders, bills of materials, stock, incoming parts, carton sizes)
- **Workforce planners & Transport Management Systems (REST)**
- **PostgreSQL & SQL Server databases**
- **General REST & OData services** (e.g., SAP, Microsoft Dynamics)

All connections are strictly **read-only**—Simulora never writes back to your ERP or database.

To refresh a plan after stock or orders change in your ERP:
1. Open the plan and expand the **From [System Name], read [date]** bar above the tabs.
2. Review any data-reading notes or expand **Under the hood** to see how records were mapped.
3. Click **Read again and make a new version**. Simulora pulls fresh records, runs a new version, and lets you compare old vs. new in one click.

---

## 6. Working with Shift Plans

When a shift plan finishes, the **Plan** tab puts the answer at the top:

- **Headline verdict:** Immediately tells you whether *Every order can be finished in time* or how many kits will be short (highlighted in red only when late or infeasible).
- **Optimality note:** Candidly states whether the plan is proven optimal, close to optimal, or a good feasible plan.
- **Key figures:**
  - **Labour cost** — total paid shift cost in your currency.
  - **People working** — headcount scheduled.
  - **Hours planned** — total scheduled work hours.
  - **Chance that every order is on time** — percentage of SimPy Monte Carlo runs where every order meets its due date despite absences and task-time variation.
- **What would help / Missing parts:** If orders cannot be completed on time, Simulora tells you the exact missing purchased components (down to the unit count) or staffing bottlenecks.
- **Roster:** Interactive schedule showing who works which shift at which station, plus daily production per kit and order fulfillment status.

> **How Simulora makes shift plans resilient:** Starting from the cheapest feasible schedule, SimPy stress-tests it. If it falls below your target reliability (default **80%** on-time), OR-Tools strategically adds people where bottlenecks actually break—stopping once the reliability target is reached or the buffer budget (default **+10% cost**) is spent. You can adjust both targets under **What it assumes**.

---

## 7. Working with Load Plans & the 3D Viewer

For shipment and load planning, the **Plan** tab includes:

- **Headline verdict & Key figures:** Freight cost, total pallets, containers booked, and chance every container arrives on time.
- **Not shipped alert:** If any pallets could not be booked, Simulora lists exactly how many and why (e.g., missed cutoff, insufficient container capacity, or weight limit).
- **Departures table:** Lists every scheduled road, rail, and sea departure with departure/arrival times, container ID and type, pallet count, and simulated on-time probability. Click any container button to inspect its 3D load.
- **Interactive 3D Container & Pallet Viewer:**
  - **Rotate:** Click and drag inside the 3D view.
  - **Zoom:** Scroll up/down.
  - **Step-by-step loading slider:** Drag the **Pallet X of Y** slider to watch the exact loading sequence from the nose of the container toward the doors on the right.
  - **Inspect an individual pallet:** Click any pallet directly in the 3D container (or click its ID in the **Loading order** list) to open a close-up 3D view of how cartons are stacked on that pallet. Use the **Layer X of Y** slider to step through layers from bottom to top.
  - **Accessibility:** Every 3D view has a complete text equivalent right beside it (**Loading order** and **On this pallet**), full keyboard navigation, and a colour-blind-safe palette.

---

## 8. Editing Assumptions & Comparing Versions

### Editing Assumptions
1. Click the **What it assumes** tab on any plan.
2. Review or edit inputs in human units (hours, dates, euros/dollars, centimetres, kilograms—never internal solver units).
3. Values that the AI assistant assumed automatically are clearly marked so you can verify or replace them.
4. Click **Make a new version** (or ask the chat assistant to adjust them). Simulora creates a brand-new version and preserves the previous one untouched.

### Comparing Versions
Whenever a conversation has two or more versions:
- Switch between versions using the **version buttons** at the top of the Plan pane.
- Click the **Compare** tab to see side-by-side differences in cost, on-time probability, completed kits/pallets, and staffing or departure changes.

---

## 9. Checking, Repeating & Auditing a Plan

Click **How it was worked out** on any finished plan to inspect the complete evidence behind the numbers:

1. **OR-Tools search rounds:** Shows every optimization stage, how many choices (decision variables) and limits (constraints) were evaluated, solve time, and optimality gap.
2. **Simulation-guided selection (Shift plans):** Shows how many candidate plans SimPy evaluated and how on-time reliability improved from the cheapest plan to the chosen plan.
3. **Independent rule checks:** Lists every business rule checked by the separate verifier and the exact number of cases verified with zero violations.
4. **SimPy stress-test summary:** Lists the number of Monte Carlo runs and every real-world uncertainty varied (absences, work-time variance, transport delays, etc.).
5. **Automated self-tests:** Reports sanity checks (such as whether the plan succeeds with zero disruptions and whether extra work never leaves more undone).

### Verify It Yourself
- **Check it again now:** Re-runs the independent rule verifier and SimPy simulation against the stored plan to prove zero rules are broken and the simulation replays identically.
- **Make this plan again and compare (Planners & Admins):** Re-solves the plan from scratch using only its saved input and compares **SHA-256 fingerprints** of the input, code, and result. Because Simulora uses fixed work budgets and deterministic random seeds, the same input produces the exact same plan on the same installation.
- **Inspect Raw Logs (Planners & Admins):**
  - Click **Show the raw record** under **How it was worked out** to inspect or download (`JSON`) the complete input, OR-Tools solver parameters & logs, SimPy settings, and raw plan output.
  - Click **Show every call** beneath a chat answer to inspect or download (`JSON`) every prompt sent to the AI model and every tool call and return value.

---

## 10. Exporting Plans to Excel

Click **Download Excel** in the plan header to export a clean, ready-to-share `.xlsx` workbook (with frozen headers, auto-sized columns, and formula-injection protection).

| Pack | Included Worksheets |
| :--- | :--- |
| **Shift Planning** | `Summary` · `Roster` (Date, Shift, Person, Station, Paid hours) · `Work` (Production per shift/station/kit) · `Orders` (Due, Ordered, Finished in time) · `How it was made` |
| **Load Planning** | `Summary` · `Departures` (Container, Type, Leaves/Arrives, Pallets, Weight, Price) · `Loading order` (Step, X/Y coordinates, Stacking, Height, Weight) · `Pallet contents` · `Not shipped` (if any) · `How it was made` |

---

## 11. Frequently Asked Questions

**Does Simulora work on mobile or small screens?**
Yes. On narrower screens, use the **All plans / Chat / Plan** toggle buttons at the top to switch cleanly between your conversation list, chat, and plan views.

**Why does making a plan take 1 to 4 minutes?**
Simulora does not return a rough heuristic guess. It runs multi-round mathematical optimization in OR-Tools, stress-tests multiple candidate schedules across hundreds of SimPy simulations, and independently verifies every constraint. You can switch to another conversation while a plan runs—work continues in the background.

**Can I stop the assistant mid-reply?**
Yes. Click **Stop** while the assistant is working to abort the current turn safely.

**Will Simulora ever modify data in our ERP or database?**
Never. Every built-in connector is strictly read-only, and Simulora enforces read-only operations at the connector and query-shaping layers.

**Does Simulora check local labour laws automatically?**
No. Simulora enforces the shift lengths, rest/break rules, weekly hour limits, and availability rules you configure in your assumptions. Always verify compliance with local labour regulations and collective agreements.
