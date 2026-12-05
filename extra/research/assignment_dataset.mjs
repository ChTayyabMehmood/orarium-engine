/* Turn a Studio dataset exported after workbook import into a shareable benchmark. */
import { readFileSync, writeFileSync } from 'node:fs';
import { normalizeDataset } from '../../frontend/js/model.mjs';

const [input, output] = process.argv.slice(2);
if (!input || !output) {
  process.exitCode = 2;
  console.error('Usage: node extra/research/assignment_dataset.mjs studio-export.json output.json');
} else {
  const source = normalizeDataset(JSON.parse(readFileSync(input, 'utf-8')));
  if (!source.assignments.length) throw new Error('The input has no teaching allocations.');
  const code = (prefix, index) => prefix + String(index + 1).padStart(3, '0');
  const roomIds = new Map(source.rooms.map((r, index) => [r.id, code(r.type === 'lab' ? 'L' : 'R', index)]));
  const mapRooms = (ids) => ids.map((id) => roomIds.get(id));
  const courses = source.courses.map((c, index) => ({ ...c, code: code('C', index),
    title: `${c.type === 'lab' ? 'Laboratory' : 'Course'} ${index + 1}`, roomLock: mapRooms(c.roomLock) }));
  const teachers = source.teachers.map((t, index) => ({ ...t, name: `Instructor ${index + 1}`,
    qualifiedCourses: [], hardUnavailable: t.role === 'visiting' ? [{ day: 'Fri', slots: [8], reason: 'Example availability' }] : [],
    availableWindows: [], labUnavailableDays: [], theoryUnavailableDays: [], typeUnavailable: null,
    soft: t.role === 'visiting' ? { avoidEarly: true, minimizeVisits: true } : {} }));
  const rooms = source.rooms.map((r) => ({ ...r, id: roomIds.get(r.id), name: roomIds.get(r.id), building: '', unavailable: [] }));
  const assignments = source.assignments.map((a) => ({ ...a, roomLock: mapRooms(a.roomLock),
    notes: '', pinned: null, coTeacherIds: [], mustPrecede: null }));
  const sections = source.sections.map((s) => ({ ...s }));
  while (courses.length < 101) {
    const index = courses.length;
    const id = code('SYN-C', index);
    const section = sections.find((s) => s.semester === 0) || sections[index % sections.length];
    courses.push({ id, code: id, title: `Supplementary course ${index + 1}`, type: 'lecture', contactHours: 1, creditHours: 1, mode: 'physical' });
    assignments.push({ id: code('SYN-A', index), courseId: id, teacherId: teachers[index % teachers.length].id,
      sectionIds: [section.id], blockPattern: [1] });
  }

  const dataset = normalizeDataset({
    meta: { name: 'Assignment 3 benchmark', institution: 'Anonymized undergraduate department', term: 'Benchmark',
      source: 'assignment-benchmark', notes: 'Workbook-derived teaching structure with synthetic identities, room capacities, section sizes and restrictions.' },
    timeGrid: { ...source.timeGrid, blocked: [{ day: 'Fri', slots: [4], reason: 'Example prayer period' },
      { day: 'Wed', slots: [7], reason: 'Example departmental activity' }] },
    constraints: { ...source.constraints }, sections, teachers, rooms, courses, assignments,
  });
  delete dataset.meta.updatedAt;
  writeFileSync(output, JSON.stringify({ dataset }, null, 2) + '\n');
}
