// One file per surface so work on different surfaces never edits the same file.
import core from "./core.json";
import host from "./host.json";
import kds from "./kds.json";
import manager from "./manager.json";
import money from "./money.json";
import pos from "./pos.json";
import reports from "./reports.json";
import staff from "./staff.json";

const messages = { ...core, ...kds, ...pos, ...host, ...manager, ...staff, ...reports, ...money };

export default messages;
