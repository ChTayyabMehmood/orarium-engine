/* Assignment CSV import: RFC-style quoted fields and explicit column names. */
export const ASSIGNMENT_TEMPLATE = 'id,courseId,teacherId,sectionIds,studentCount,roomLock\nA-001,CS-101,T-001,BSCS-1A|BSCS-1B,60,R-101|R-102\n';

export function parseAssignmentCSV(text) {
  const rows = [];
  let row = [], cell = '', quoted = false, closed = false;
  text = String(text).replace(/^\uFEFF/, '');
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') { quoted = false; closed = true; }
      else cell += c;
    } else if (c === '"' && !cell && !closed) quoted = true;
    else if (c === '"') throw new Error('Unexpected quote in CSV field.');
    else if (c === ',') { row.push(cell); cell = ''; closed = false; }
    else if (c === '\r' || c === '\n') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); if (row.some((x) => x.trim())) rows.push(row);
      row = []; cell = ''; closed = false;
    } else if (closed && !/\s/.test(c)) throw new Error('Unexpected text after a quoted CSV field.');
    else if (!closed) cell += c;
  }
  if (quoted) throw new Error('Unclosed quoted CSV field.');
  row.push(cell); if (row.some((x) => x.trim())) rows.push(row);
  if (rows.length < 2) throw new Error('CSV must contain a header and at least one assignment.');
  const header = rows.shift().map((x) => x.trim());
  const required = ['id', 'courseId', 'teacherId', 'sectionIds'];
  if (new Set(header).size !== header.length || required.some((x) => !header.includes(x))) {
    throw new Error(`CSV requires unique headers: ${required.join(', ')}.`);
  }
  const seen = new Set();
  return rows.map((fields, i) => {
    if (fields.length !== header.length) throw new Error(`Row ${i + 2}: expected ${header.length} fields.`);
    const item = Object.fromEntries(header.map((h, j) => [h, fields[j].trim()]));
    if (required.some((h) => !item[h])) throw new Error(`Row ${i + 2}: id, course, teacher and section IDs are required.`);
    if (seen.has(item.id)) throw new Error(`Row ${i + 2}: duplicate assignment ID ${item.id}.`);
    seen.add(item.id);
    const sectionIds = item.sectionIds.split('|').map((s) => s.trim()).filter(Boolean);
    if (!sectionIds.length || new Set(sectionIds).size !== sectionIds.length) throw new Error(`Row ${i + 2}: invalid or duplicate section IDs.`);
    const studentCount = item.studentCount ? Number(item.studentCount) : null;
    if (studentCount !== null && (!Number.isInteger(studentCount) || studentCount < 1)) throw new Error(`Row ${i + 2}: attendance must be a positive whole number.`);
    return { id: item.id, courseId: item.courseId, teacherId: item.teacherId, sectionIds, studentCount,
      roomLock: item.roomLock ? item.roomLock.split('|').map((x) => x.trim()).filter(Boolean) : [] };
  });
}
