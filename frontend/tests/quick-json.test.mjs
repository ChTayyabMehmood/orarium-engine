import assert from 'node:assert/strict';
import fs from 'node:fs';
import { normalizeDataset } from '../js/model.mjs';
import { prepareQuickJson } from '../js/quick-json.mjs';
import { api } from '../js/api.mjs';
import { compileEngineProblem } from '../js/engine.mjs';

const data = normalizeDataset(JSON.parse(fs.readFileSync(new URL('../data/seed.json', import.meta.url))));
const existing = data.teachers[0];
const section = data.sections[0];
const day = data.timeGrid.days[0];
const slot = Number(data.timeGrid.slots[0].id ?? data.timeGrid.slots[0].slot_id);
const input = { sections: [{ id: section.id, strength: 33 }, { id: 'NEW-S', label: 'New section', strength: 20 }],
  teachers: [{ id: existing.id, availableWindows: [{ day, slots: [slot] }], hardUnavailable: [] },
    { id: 'NEW-T', name: 'New teacher', hardUnavailable: [{ day, slots: [slot] }] }] };
const { dataset, counts } = prepareQuickJson(data, input);
assert.deepEqual(counts, { sections: 2, teachers: 2, rooms: 0, courses: 0, assignments: 0 });
assert.equal(dataset.sections.find((s) => s.id === section.id).strength, 33);
assert.deepEqual(dataset.teachers.find((t) => t.id === existing.id).availableWindows[0].slots, [slot]);
assert.deepEqual(dataset.teachers.find((t) => t.id === existing.id).soft, existing.soft);
assert.deepEqual(dataset.assignments, data.assignments);
assert.notEqual(data.sections.find((s) => s.id === section.id).strength, 33);
assert.throws(() => prepareQuickJson(data, { teachers: [{ id: existing.id, hardUnavailable: [{ day: 'Bad', slots: [slot] }] }] }), /valid day/);
assert.throws(() => prepareQuickJson(data, { sections: [{ id: 'x', label: 'A' }, { id: 'x', label: 'B' }] }), /duplicate/);
assert.throws(() => prepareQuickJson(data, { teachers: [{ id: existing.id, availble: [] }] }), /unknown fields/);
assert.throws(() => prepareQuickJson(data, { sections: [{ id: 'NEW' }] }), /need a label/);
const fresh = normalizeDataset({ timeGrid: data.timeGrid, teachers: [], sections: [], rooms: [], courses: [], assignments: [] });
const complete = { sections: [{ id: 'S', label: 'Section', strength: 25 }],
  teachers: [{ id: 'T', name: 'Teacher', availableWindows: [{ day, slots: [slot] }], hardUnavailable: [{ day, slots: [slot] }] }],
  rooms: [{ id: 'R', name: 'Room', type: 'lecture', capacity: 30 }],
  courses: [{ id: 'C', code: 'C', type: 'lecture', contactHours: 1 }],
  assignments: [{ id: 'A', teacherId: 'T', courseId: 'C', sectionIds: ['S'] }] };
const imported = prepareQuickJson(fresh, complete).dataset;
const problem = compileEngineProblem(imported);
assert.equal(problem.offerings[0].teacher_id, 'T');
assert.equal(problem.offerings[0].course_id, 'C');
assert.deepEqual(problem.teachers[0].available_windows[0].slots, [slot]);
assert.deepEqual(problem.teachers[0].unavailable[0].slots, [slot]);
assert.throws(() => prepareQuickJson(fresh, { ...complete, assignments: [{ ...complete.assignments[0], teacherId: 'missing' }] }), /unknown teacher/);
assert.throws(() => prepareQuickJson(fresh, { ...complete, courses: [{ ...complete.courses[0], type: 'lab' }] }), /3 contact hours/);
globalThis.fetch = async () => ({ ok: false, status: 404, json: async () => { throw Error('HTML'); } });
await assert.rejects(api('/api/check', {}), /does not provide.*run_frontend.py/);
console.log('Quick JSON validates and merges records; missing API gives startup guidance.');
