// Reads one diagram per line (JSON) on stdin, prints one list of issues per line.
import { createInterface } from 'node:readline';
import { DiagramLinter } from '@wokwi/diagram-lint';

const linter = new DiagramLinter();
for await (const line of createInterface({ input: process.stdin })) {
  if (!line.trim()) continue;
  const { issues } = linter.lint(JSON.parse(line));
  console.log(JSON.stringify(issues.map((i) => `${i.severity} ${i.rule}: ${i.message}`)));
}
