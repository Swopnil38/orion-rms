// One file per surface so work on different surfaces never edits the same file.
import core from "./core.json";
import assistant from "./assistant.json";
import host from "./host.json";
import intelligence from "./intelligence.json";
import kds from "./kds.json";
import manager from "./manager.json";
import pos from "./pos.json";
import reports from "./reports.json";
import staff from "./staff.json";

const messages = { ...core, ...kds, ...pos, ...host, ...manager, ...staff, ...reports, ...intelligence, ...assistant };

export default messages;
