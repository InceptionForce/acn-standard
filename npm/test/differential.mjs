// The TypeScript validator against the Python reference's verdicts on
// mutated envelopes. Generate the cases first:
//   python py/tools/validator_cases.py /tmp/cases.json
//   node npm/test/differential.mjs /tmp/cases.json
import fs from "node:fs";
import {checkEnvelope} from "../dist/index.js";

const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const disagreements = [];
for (const item of cases) {
  const result = checkEnvelope(item.envelope);
  if (result.valid !== item.valid) {
    disagreements.push({mutation: item.mutation, python: item.valid ? "valid" : item.error,
      typescript: result.valid ? "valid" : result.error});
  }
}
const valid = cases.filter(item => item.valid).length;
console.log(`${cases.length} cases (${valid} valid, ${cases.length - valid} invalid): ` +
  `${cases.length - disagreements.length} agree, ${disagreements.length} disagree`);
for (const item of disagreements.slice(0, 25)) console.log(JSON.stringify(item));
process.exit(disagreements.length ? 1 : 0);
