// One file per surface so work on different surfaces never edits the same file.
import core from "./core.json";
import assistant from "./assistant.json";
import customerDisplay from "./display.json";
import engagement from "./engagement.json";
import host from "./host.json";
import integrations from "./integrations.json";
import intelligence from "./intelligence.json";
import kds from "./kds.json";
import ledger from "./ledger.json";
import manager from "./manager.json";
import money from "./money.json";
import pos from "./pos.json";
import printing from "./printing.json";
import publicGuest from "./public.json";
import reports from "./reports.json";
import staff from "./staff.json";

const messages = {
  ...core,
  ...kds,
  ...customerDisplay,
  ...pos,
  ...printing,
  ...host,
  ...manager,
  ...staff,
  ...reports,
  ...intelligence,
  ...assistant,
  ...money,
  ...integrations,
  ...ledger,
  ...engagement,
  ...publicGuest,
};

export default messages;
