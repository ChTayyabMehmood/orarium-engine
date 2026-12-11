"""Generate the editable Assignment 3 report from measured results and screenshots."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import median

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("figures", type=Path)
    parser.add_argument("captures", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--demo-url", default="")
    args = parser.parse_args()

    def load(name):
        return json.loads((args.evidence / f"{name}.json").read_text(encoding="utf-8"))

    baseline = load("baseline-report")
    problem = load("problem")
    cold = [load(f"cold-{size}") for size in (8, 15, 23)]
    warm = [load(f"warm-{rate}") for rate in ("0.00", "0.08", "0.30")]
    improve = load("improve")
    before = improve["runs"][0]["convergence"][0]["soft"]
    ga, sa = (improve["summary"][m] for m in ("ga", "sa"))
    final = baseline["evaluation"]["soft"]
    domains = baseline["domain_sizes"]
    full = cold[-1]["summary"]
    courses = problem["courses"]
    sections = problem["sections"]
    teachers = problem["teachers"]
    rooms = problem["rooms"]
    offerings = problem["offerings"]
    blocks = sum(len(o["block_pattern"]) for o in offerings)
    classrooms = sum(1 for room in rooms if room.get("type") == "lecture")
    labs = sum(1 for room in rooms if room.get("type") == "lab")
    grid = problem["time_grid"]
    grid_positions = len(grid["days"]) * len(grid["slots"])
    attempt = (baseline.get("attempts") or [{}])[0]
    initial_hard = attempt.get("initial", {}).get("hard")
    tabu_hard = attempt.get("tabu", {}).get("hard")
    ga_gain = (before - ga["soft"]["mean"]) / before * 100 if before else 0
    sa_gain = (before - sa["soft"]["mean"]) / before * 100 if before else 0
    doc = Document()
    section = doc.sections[0]
    section.page_height, section.page_width = Inches(11), Inches(8.5)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Inches(1)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Times New Roman", Pt(12)
    normal.paragraph_format.line_spacing = 1.10
    normal.paragraph_format.space_after = Pt(6)
    for name, size in (("Title", 19), ("Heading 1", 15), ("Heading 2", 13), ("Caption", 10), ("Footer", 10)):
        style = doc.styles[name]
        style.font.name, style.font.size = "Times New Roman", Pt(size)
        style.font.color.rgb = RGBColor.from_string("161616")
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(0)
    title_style = doc.styles["Title"]
    for border in title_style._element.xpath("./w:pPr/w:pBdr"):
        border.getparent().remove(border)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    doc.core_properties.title = "Orarium — Intelligent University Timetable Scheduling"
    doc.core_properties.subject = "Assignment 3 · Complex Computing Problem"
    doc.core_properties.author = ""

    def p(value, style=None):
        return doc.add_paragraph(value, style)

    def h(value):
        doc.add_heading(value, 2)

    def page(value):
        doc.add_page_break()
        doc.add_heading(value, 1)

    def table(headers, rows, numeric=()):
        grid = doc.add_table(rows=1, cols=len(headers))
        grid.style = "Table Grid"
        grid.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for idx, values in enumerate([headers, *rows]):
            cells = grid.rows[0].cells if idx == 0 else grid.add_row().cells
            cells[0]._tc.getparent().get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for col, (cell, val) in enumerate(zip(cells, values)):
                para = cell.paragraphs[0]
                para.paragraph_format.space_after = Pt(3)
                para.paragraph_format.space_before = Pt(3)
                if col in numeric:
                    para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                run = para.add_run(str(val))
                run.font.size = Pt(10.5)
                if idx == 0:
                    run.bold = True
                    shading = OxmlElement("w:shd")
                    shading.set(qn("w:fill"), "E9EFF3")
                    cell._tc.get_or_add_tcPr().append(shading)

    def figure(path, caption, width=6.35):
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.keep_with_next = True
        para.add_run().add_picture(str(path), width=Inches(width))
        p(caption, "Caption")

    def avg(item, key, digits=1):
        row = item[key]
        return f"{row['mean']:.{digits}f} ± {row['stdev']:.{digits}f}"

    doc.add_heading("Orarium", 0)
    p("Intelligent University Timetable Scheduling", "Subtitle")
    p("Assignment 3  ·  Complex Computing Problem")
    p("Artificial Intelligence  ·  BSCS 5")
    p("Department of Computer Science, Bahria University Lahore Campus")
    p("Group number ____________________")
    p("Group members: Tayyab Mehmood (03-134242-092)")
    p("Samama Ahmed (03-134242-084); Talha (03-134242-073)")
    h("Abstract")
    p(f"Orarium builds one weekly timetable for a department that shares faculty and rooms across programmes. On the anonymized benchmark, the production engine placed {blocks} sessions across {len(sections)} sections and passed independent verification with zero hard violations. The resulting soft score was {final:,}. The comparison tested custom genetic algorithm (GA) and simulated annealing (SA) implementations using ten random seeds per condition.")
    p(f"At the full cold-start workload, SA ended with a mean hard penalty of {full['sa']['hard']['mean']:.1f}, compared with {full['ga']['hard']['mean']:.1f} for GA. Both methods returned infeasible schedules in all ten cold-start runs at 300 evaluations. Starting from an already feasible schedule gave a separate test of quality improvement. The recommended deployment uses the verified hybrid search for construction and scoped repair for disruptions.")
    h("Report map")
    p("Pages 2–5 cover the problem, data, constraints, and objective. Pages 6–8 describe the algorithms, implementation, and re-scheduling. Pages 9–11 report the experiments and discuss deployment. Page 12 records the reproduction steps and sources.")

    page("1. Department problem and stakeholders")
    p("A semester schedule coordinates a set of classes that compete for the same periods, teachers, classrooms, and laboratories. The operational question is whether every assigned class can receive its required hours, within faculty and room restrictions, while leaving workable days for students and teachers. The system’s input is the finalized teaching allocation. Its weekly output determines time and room for each block.")
    h("Stakeholder priorities")
    table(["Stakeholder", "Needs from one departmental schedule"], [
        ("Students", "Complete contact hours, short gaps, fewer visits, early light days, and suitable rooms."),
        ("Instructors", "Respect for hard unavailability and workload limits, fewer idle hours and avoidable trips."),
        ("Coordinator", "One consistent data source, explainable findings, validated manual edits, and local repairs."),
        ("Head of department", "Transparent trade-offs, reliable approval, and audit history."),
        ("Administration", "Approved room usage, protected activities, clean exports, and traceable versions."),
    ])
    h("Scope")
    p("The study targets Monday to Friday undergraduate scheduling for BSCS, BSIT, and BSAI. Other programmes can be created in Studio. The Fall workbook contains separate evening graduate sheets that require a separate policy decision. Physical and online instruction share teacher and student constraints. Required equipment and classroom eligibility apply to physical sessions.")
    h("Assumptions")
    p("A teaching allocation has one primary instructor and one or more whole sections. A shared class can carry an attendance override. The timetable covers a repeatable teaching week. Student-level elective combinations and co-teaching would require enrollment or workload data at finer granularity. Travel is approximated through room changes, since the source lacks building travel times.")

    page("2. Dataset and validation")
    p("The source was the Fall 2026 departmental timetable supplied with the assignment. The importer recognises programme-sheet headings, reads teacher and course identifiers, and reconstructs timed blocks. It normalises aliases and common punctuation. Instances such as unscheduled projects, timetable rows outside the daytime grid, and identical shared placements are listed for coordinator review.")
    table(["Entity", "Assignment benchmark", "Assignment minimum"], [
        ("Courses", str(len(courses)), "101"), ("Sections", str(len(sections)), "16"),
        ("Faculty records", str(len(teachers)), "35"),
        ("Classrooms", str(classrooms), "8"), ("Laboratories", str(labs), "5"),
        ("Weekly grid positions", str(grid_positions), "Confirm with advisor"),
        ("Allocations and blocks", f"{len(offerings)} allocations, {blocks} blocks", "Realistic department")
    ], (1, 2))
    h("Anonymization and provenance")
    p("The benchmark retains programme, section, timetable workload, and allocation relationships. Instructor names, course titles and codes, and room names use aliases. Historical placements and row notes were removed. Eight explicitly synthetic courses bring the published dataset up to the required 101. The benchmark uses assumed enrollment of 40 per section, 80 seats per room, and example visiting-faculty restrictions. Its Friday and activity windows are illustrative.")
    p("Studio loads saved JSON or the timetable workbook through a preview. The loader reports inconsistent IDs, missing relationships, bad teaching patterns, and missing eligible rooms. The canonical problem and verifier perform another check. Capacity, staff identity and limits, and institutional periods require department confirmation before the production import can be approved.")
    h("Reproducible evidence")
    p("The anonymous dataset and schema notes are included with the source. Experiment JSON files preserve the final verifier findings per seed, best-score traces, measured runtime, parameters, and sample standard deviations. The separate private workbook and operational history are outside the submission bundle.")

    page("3. Formulation and search space")
    p("Let B be the set of mandatory teaching blocks and P be the period set. Each b in B has a fixed duration, teacher, participating sections, and candidate resources. The decision xᵦ chooses one allowed tuple (day, start, room) from domain Dᵦ. A candidate occupies consecutive periods from its start for the block duration. Online blocks use a null room.")
    p("An equivalent binary formulation uses zᵦ,ₚ = 1 when placement p in Dᵦ is chosen. The sum of zᵦ,ₚ over Dᵦ is exactly one. For each teacher, section, or physical room and each day-period, the sum of chosen placements that occupy that resource and period is at most one. Bounds on daily and weekly occupancy express load limits. A consecutive limit caps the length of every occupied run.")
    h("Hard feasibility")
    table(["Domain filters", "Constraints across placements"], [
        ("Working periods and institutional closures", "Teacher, section, and physical-room overlap"),
        ("Faculty role-specific and course-type availability", "Complete hours and fixed teaching allocations"),
        ("Room type, seats, equipment, and room allowlists", "Weekly, daily, and consecutive faculty limits"),
        ("Fixed starts, room closures, approved lab windows", "Section daily limits and configured spread rules"),
    ])
    p("The default grid has nine one-hour periods from 08:30 to 17:30. A three-credit theory allocation takes one two-period block and one single-period block, with either chronological order. A one-credit lab takes three consecutive periods in an approved window. A theory class that reaches the last slot incurs a soft penalty. Labs are outside that penalty.")
    h("Exhaustive enumeration")
    exponent = sum(math.log10(x) for x in domains)
    p(f"The benchmark’s {len(domains)} individual domains range from {min(domains)} to {max(domains)} placements, with median {median(domains):.0f}. Their Cartesian product contains roughly 10^{exponent:.1f} assignments before joint clashes are checked. Even checking one billion combinations a second would leave an impractical search. Classical timetable feasibility has NP-complete variants [1].")

    page("4. Objective and trade-offs")
    p("Candidates are ranked lexicographically by (hard penalty, soft penalty). The hard penalty aggregates the amount of rule infringement for search guidance. The independent verifier separately counts findings and accepts a candidate only when that count reaches zero. Within the same hard rank, the system minimizes the weighted sum of the following soft terms.")
    table(["Terms", "Weights", "Scheduling preference"], [
        ("Student gap, excess gap, fragmentation", "20, 150, 40", "Avoid long splits and extra groups per day."),
        ("Consecutive load and teacher balance", "8, 12", "Avoid long runs and redistribute overloaded days."),
        ("Faculty wishes, idle time, extra trips", "10, 6, 10", "Respect preferences and reduce campus overhead."),
        ("Course spread, late theory", "8, 6", "Separate meetings and favor an earlier finish."),
        ("Extra days, minimum days, early start", "40, 20, 6", "Favor four days and earlier short days."),
        ("Room switching, room stability, seat slack", "12, 8, 1", "Reduce movement and favor a good room fit."),
        ("Section fairness, lunch preference", "25, 40", "Limit disparities and protect lunch when enabled."),
    ], (1,))
    p("These default weights model hypothetical department priorities for the assignment. The strong excess-gap term gives a reason to accept a modest preference miss to eliminate a long interruption. A section’s early-start penalty is capped below the cost of an extra teaching day. Days with one or two hours carry double the early-start units of three- or four-hour days. The coordinator can review these priorities in Settings.")
    p("Total penalty depends on the dataset and settings. For example, seat slack contributed 10,160 points in the verified benchmark baseline because all rooms were assigned the same provisional capacity. This component raises the absolute score with little effect on ranking under uniform capacity. Track individual terms when comparing policies and compare scores on the same instance.")

    page("5. Algorithm design")
    h("Genetic algorithm")
    p("The chromosome stores one domain placement for each session block in stable order. Initial chromosomes come from a common seeded construction and nearby one-gene variants. Tournament selection samples three candidates and chooses the lowest-ranked parent. Uniform crossover inherits each gene with equal probability from either parent. Mutation replaces each gene with a sampled legal-domain placement at a specified per-gene rate. The lowest-ranked candidates survive in a population of 12.")
    p("Domain membership ensures that an individual room and period are eligible for each block. A child can still clash with another block. The bounded repair step picks one clashing gene and tries either its first parent’s placement or a new in-domain placement. The repaired candidate replaces the child when rank improves. This evaluation is counted against the same budget as every other proposal.")
    h("Simulated annealing")
    p("SA stores one complete placement vector. Each proposal changes one block to another admissible placement. The algorithm accepts hard improvements immediately. At equal hard penalty it accepts soft improvements and may accept a worse soft move with probability exp(−Δ/T). It rejects moves with a higher hard penalty. Temperature begins at the larger of 1 and a tenth of the initial soft score. Each step multiplies it by 0.997, with floor 0.5. The best state is retained separately from the current state.")
    h("Production search")
    if initial_hard is not None and tabu_hard is not None:
        p(f"The deployed engine uses custom construction followed by tabu search, large-neighborhood search, and annealing as configured. The larger moves can escape conflicts that a single placement change cannot resolve. In the recorded baseline, tabu reduced the initial hard penalty from {initial_hard} to {tabu_hard}. Large-neighborhood search reached zero. Independent validation and final polishing produced the published experiment baseline at zero findings and soft score {final:,}.")
    else:
        p(f"The deployed engine uses custom construction followed by tabu search, large-neighborhood search, and annealing as configured. The larger moves can escape conflicts that a single placement change cannot resolve. Independent validation and final polishing produced the published experiment baseline at zero findings and soft score {final:,}.")
    p("The GA and SA ideas follow Holland [2] and Kirkpatrick and colleagues [3]. The project implements its own operators, evaluation, and repair in Python. Python libraries provide the web server, data handling, testing, and figures.")

    page("6. Implementation and operator workflow")
    p("Studio is served from a local Python process, with browser controls for importing and editing records, inspecting schedules, and previewing edits. The browser sends a canonical problem to the engine. The engine validates input, constructs domains and runs the requested search. The same timetable can be inspected by section, instructor, or room.")
    figure(args.captures / "studio-week.png", "Figure 1. Verified timetable grid captured from the anonymized Studio demonstration.", 6.4)
    p("The Problems view lists hard findings separately from the soft Quality view. Export checks that every required block is placed and valid. Publication independently derives the problem from the records it saves, then verifies the schedule again. The workbook export includes a departmental master, sections, teachers, rooms, and a class list.")
    p("The local process stores versioned snapshots and recovers the latest work when browser storage is empty. Private operating data remains separate from the anonymous assignment files.")

    page("7. Re-scheduling and recovery")
    p("When a room is closed or a teacher is unavailable, the operator chooses exact periods and reviews the affected sessions. The repair engine treats locked and out-of-scope placements as fixed. It searches among the remaining placements and ranks fewer changed blocks ahead of soft improvement. It verifies the complete week before a proposal can be accepted.")
    figure(args.captures / "studio-repair.png", "Figure 2. Actual room-closure repair preview captured in the demonstration.", 6.4)
    p("The recording closes one room during a single session, previews the move, and accepts it. A separately locked session and every unaffected placement were retained. The export after repair verifies the updated schedule. A failure leaves the original snapshot available and reports the blocked or incomplete scope.")
    p("Branch-and-bound searches the selected domains when the scope is small. If the bounded exact search cannot finish, a scoped tabu search continues within the same selected groups and locks. This preserves the operator’s control over which placements can change. The workflow never automatically expands into full regeneration.")

    page("8. Cold-start results and scalability")
    p("Each condition used seeds 42–51, twelve GA individuals, and a budget of 300 objective evaluations including the initial score and any GA repair. The cold comparison uses a seeded construction for both methods. Wall time includes domain construction and independent verification. Mean and sample standard deviation describe the ten runs.")
    rows = []
    for result in cold:
        for method, item in result["summary"].items():
            size = result["size"]
            rows.append((f"{size['sections']} / {size['blocks']}", method.upper(), f"{item['verified_feasible']}/10",
                         avg(item, "hard"), avg(item, "soft"), avg(item, "runtime_sec", 2)))
    table(["Sections / blocks", "Method", "Feasible", "Hard penalty", "Soft penalty", "Seconds"], rows, (2, 3, 4, 5))
    figure(args.figures / "scaling.png", "Figure 3. Runtime rose with the number of required blocks. Error bars show one sample standard deviation.")
    p("The size study uses nested, interleaved programme subsets and keeps shared allocations intact. Resource inventory stays fixed. This design isolates growing class volume and has a narrower scope than adding whole departments with new room or staff pools. These cold soft scores describe infeasible schedules and must be interpreted after hard penalty and feasibility.")

    page("9. Error analysis and feasible quality")
    figure(args.figures / "cold-convergence.png", "Figure 4. Best hard penalty over 300 full-instance cold evaluations. Shading shows one sample standard deviation.")
    p(f"Across the ten full-size cold trials, the independent verifier counted {sum(full['ga']['verifier_findings'].values())} GA findings and {sum(full['sa']['verifier_findings'].values())} SA findings. GA’s findings at this setting were section daily-cap breaches. SA had {full['sa']['verifier_findings'].get('SECTION_DAILY_CAP', 0)} daily-cap findings and {full['sa']['verifier_findings'].get('ROOM_OVERLAP', 0)} room-overlap findings, with smaller counts of section and instructor overlap. The cap couples multiple classes on the same day. A repair limited to a clashing gene has few direct ways to address that aggregate overload.")
    h("A controlled quality-improvement trial")
    p(f"A separate trial first used legal moves to perturb the verified baseline while retaining feasibility. Both methods then shared that starting score of {before:,} and each had 500 evaluations per seed. Final mean soft scores were {avg(ga, 'soft')} for GA and {avg(sa, 'soft')} for SA. The independent verifier accepted {ga['verified_feasible']}/10 GA runs and {sa['verified_feasible']}/10 SA runs. This comparison measures improvement from a known feasible initial state.")

    page("10. Sensitivity and deployment recommendation")
    figure(args.figures / "feasible-convergence.png", "Figure 5. Best soft penalty from the perturbed feasible start. Shading shows one sample standard deviation.")
    table(["GA mutation rate", "GA feasible", "GA mean soft ± SD", "SA reference mean soft ± SD"], [
        (f"{r['parameters']['mutation']:.2f}", f"{r['summary']['ga']['verified_feasible']}/10",
         avg(r["summary"]["ga"], "soft"), avg(r["summary"]["sa"], "soft")) for r in warm
    ], (0, 1, 2, 3))
    p(f"In the 500-evaluation trial, GA averaged {avg(ga, 'runtime_sec', 2)} s and SA averaged {avg(sa, 'runtime_sec', 2)} s. The sensitivity study reused the polished baseline for every rate. At 300 evaluations none of the tested mutation rates improved that baseline. This shows a plateau for this instance and budget. The perturbed-start trial tests whether quality can change when more improvement is available.")
    p(f"Keep the verified hybrid search for departmental deployment. Retain SA as a polishing technique. It lowered the hard penalty more effectively in the cold trials and cut the perturbed feasible start by about {sa_gain:.1f}% on average. GA improved that start by about {ga_gain:.1f}% on average. The recorded feasible baseline relied on the larger production search. Treat these results as evidence for the observed workload, evaluation budgets, and machines.")

    page("11. Ethics, limitations, and reproducibility")
    h("Fairness and accountability")
    p("A compact student week can shift inconvenient hours onto instructors. The quality review should compare late and early assignments, idle hours, and campus visits across permanent and visiting faculty. Where the department can lawfully supply rank information, use it to audit whether junior faculty receive fewer preferred slots. Record policy weights and review objections before the coordinator approves a version.")
    p("Department staff should verify room capacities, closures, and faculty availability. The coordinator owns the timetable decision. The engine publishes only a verified result under its input rules. The experimental dataset uses assigned aliases and synthetic restrictions, and the web demo uses those same anonymous records.")
    h("Reproduction")
    p("Run python3 run_frontend.py from the source folder. Import extra/datasets/assignment-3.json or generate the experiment data with python3 -m extra.research.assignment_benchmark --out evidence. The included README lists verification commands, the evaluation budgets, and the captured results. The experiments use Python with no external optimization solver.")
    if args.demo_url:
        para = p("Web demonstration  ")
        link = OxmlElement("w:hyperlink")
        link.set(qn("r:id"), para.part.relate_to(args.demo_url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = "Open the anonymized Orarium demo"
        run.append(text)
        link.append(run)
        para._p.append(link)
    h("Sources and development disclosure")
    p("[1] Even, S., Itai, A., and Shamir, A. 1976. On the Complexity of Timetable and Multicommodity Flow Problems. SIAM Journal on Computing. doi:10.1137/0205048.")
    p("[2] Holland, J. H. 1992. Adaptation in Natural and Artificial Systems. MIT Press. Original edition 1975.")
    p("[3] Kirkpatrick, S., Gelatt, C. D., Jr., and Vecchi, M. P. 1983. Optimization by Simulated Annealing. Science 220(4598), 671–680. doi:10.1126/science.220.4598.671.")
    p("Project inputs include the Assignment 3 handout, advisor scheduling rules supplied with the brief, the Fall 2026 workbook, and the existing Orarium codebase. Codex assisted with integration, benchmarking, tests, documentation, and preparation of this report and demo. Group members should review the artifacts and describe their own verified contributions separately.")
    doc.save(args.out)


if __name__ == "__main__":
    main()
