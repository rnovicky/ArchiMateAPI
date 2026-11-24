// Runs the ArchiMate Browser's own graph functions on a model and writes
// their results as JSON. Started by build_parity.py; see there.
//
//   node export_parity.mjs <copy of the browser's js folder> <model.json> <output.json>
//
// Nothing here re-implements a rule: every result comes from the browser's
// code (store.js, impact.js, explorer.js, nesting.js). Ids are written as XMI
// identifiers, because database ids differ from one import to the next.

import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const [jsDir, modelFile, outFile] = process.argv.slice(2);

// The modules expect a browser. They need these names only to load.
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.window = { location: { href: 'http://localhost/' } };
globalThis.document = { documentElement: {} }; // i18n.js sets the page's language

const load = name => import(pathToFileURL(path.join(jsDir, name)).href);
const { api } = await load('api.js');
const { ModelStore } = await load('store.js');
const { analyse, toCsv, DEFAULT_TYPES } = await load('impact.js');
const { hiddenNeighbours, hiddenByType } = await load('explorer.js');
const { computeNesting } = await load('nesting.js');
const { layerOf, RELATIONSHIP_TYPES, ELEMENT_TYPES } = await load('archimate.js');

const model = JSON.parse(readFileSync(modelFile, 'utf8'));
api.listElements = async () => model.elements;
api.listRelationships = async () => model.relationships;
api.listViews = async () => model.views;
api.organizations = async () => model.organizations;
// Loaded with the model, but not used by the graph functions.
api.stats = async () => null;
api.propertyIndex = async () => [];

const store = new ModelStore({ id: model.id });
await store.load();

const elements = [...store.elements.values()].sort((a, b) => a.id - b.id);
const exmi = id => store.element(id).xmiIdentifier;
const rxmi = id => store.relationship(id).xmiIdentifier;
const eid = xmi => elements.find(e => e.xmiIdentifier === xmi).id;
const sorted = xs => [...xs].sort();

const DIRECTIONS = ['both', 'out', 'in'];

// ---------------------------------------------------------------- neighbourhood (HLP-1) and its relationships (rule 5)

function neighbourhood(seeds, depth, direction, { elementTypes = null, layers = null, relationshipTypes = null } = {}) {
  const elementOk = e => (!elementTypes || elementTypes.includes(e.type)) && (!layers || layers.includes(layerOf(e.type).key));
  const relOk = r => !relationshipTypes || relationshipTypes.includes(r.type);
  const ids = store.neighbourhood(seeds.map(eid), depth, { elementOk, relOk, direction });
  return {
    seeds, depth, direction, elementTypes, layers, relationshipTypes,
    elements: sorted([...ids].map(exmi)),
    relationships: sorted(store.relationshipsForDiagram(ids, relOk).map(r => r.xmiIdentifier)),
  };
}

const neighbourhoods = [];
for (const e of elements) {
  for (const depth of [1, 2, 3]) {
    for (const direction of DIRECTIONS) neighbourhoods.push(neighbourhood([e.xmiIdentifier], depth, direction));
  }
}
// several seeds, and filters
for (const direction of DIRECTIONS) {
  neighbourhoods.push(neighbourhood(['app-shop', 'app-kafka'], 1, direction));
  neighbourhoods.push(neighbourhood(['req-trace', 'proc-order'], 2, direction));
  neighbourhoods.push(neighbourhood(['proc-order'], 2, direction, { relationshipTypes: ['Triggering'] }));
  neighbourhoods.push(neighbourhood(['proc-order'], 1, direction, { relationshipTypes: ['Serving', 'Realization', 'Access'] }));
  neighbourhoods.push(neighbourhood(['app-erp'], 2, direction, { layers: ['application'] }));
  neighbourhoods.push(neighbourhood(['app-erp'], 2, direction, { elementTypes: ['ApplicationComponent', 'SystemSoftware', 'Node'] }));
  neighbourhoods.push(neighbourhood(['app-kafka'], 2, direction, { relationshipTypes: ['Flow', 'Association', 'Influence'] }));
  neighbourhoods.push(neighbourhood(['goal-fast'], 1, direction, { layers: ['motivation'], relationshipTypes: ['Influence'] }));
  // a filter that leaves the junctions out: nothing is reached through them
  neighbourhoods.push(neighbourhood(['proc-order'], 2, direction, { elementTypes: ['BusinessProcess'] }));
  // a seed that the filter would leave out is kept
  neighbourhoods.push(neighbourhood(['goal-fast'], 1, direction, { layers: ['application'] }));
}

// ---------------------------------------------------------------- relationships of a set (rule 5)

function relationshipsOf(set, relationshipTypes = null) {
  const relOk = r => !relationshipTypes || relationshipTypes.includes(r.type);
  const ids = new Set(set.map(eid));
  return { elements: set, relationshipTypes, relationships: sorted(store.relationshipsForDiagram(ids, relOk).map(r => r.xmiIdentifier)) };
}

const all = elements.map(e => e.xmiIdentifier);
const relationshipsOfSets = [
  relationshipsOf(all),
  relationshipsOf(all, ['Flow']),
  relationshipsOf(all, ['Association', 'Influence']),
  relationshipsOf(['app-shop', 'app-kafka']),
  relationshipsOf(['app-shop', 'app-kafka', 'req-trace']),
  relationshipsOf(['app-shop', 'app-kafka', 'req-trace', 'goal-fast']),
  relationshipsOf(['app-shop', 'app-kafka', 'goal-fast']),
  relationshipsOf(['req-trace', 'goal-fast']),
  relationshipsOf(['app-erp', 'app-erp-billing', 'app-erp-stock', 'grp-core']),
  relationshipsOf(['proc-order', 'junc-and', 'junc-or', 'proc-invoice', 'proc-ship']),
  relationshipsOf(['app-orphan']),
  relationshipsOf([]),
];

// ---------------------------------------------------------------- impact (HLP-3)

function impact(starts, direction, maxDepth, types = DEFAULT_TYPES) {
  const a = analyse(store, starts.length === 1 ? eid(starts[0]) : starts.map(eid), { direction, types, maxDepth });
  const results = {};
  for (const r of a.results.values()) results[exmi(r.id)] = { level: r.level, via: rxmi(r.via), from: exmi(r.from) };
  return { starts, direction, maxDepth, types, results, maxLevel: a.maxLevel, truncated: a.truncated, csv: toCsv(store, a, ',') };
}

const impacts = [];
for (const e of elements) {
  for (const direction of ['impact', 'dependencies']) {
    for (const maxDepth of [1, 2, 5]) impacts.push(impact([e.xmiIdentifier], direction, maxDepth));
  }
}
for (const direction of ['impact', 'dependencies']) {
  impacts.push(impact(['app-shop', 'app-kafka'], direction, 5));
  impacts.push(impact(['app-erp', 'proc-order'], direction, 2));
  impacts.push(impact(['app-erp'], direction, 5, RELATIONSHIP_TYPES));
  impacts.push(impact(['req-trace'], direction, 5, RELATIONSHIP_TYPES));
  impacts.push(impact(['goal-fast'], direction, 3, ['Influence', 'Association']));
  impacts.push(impact(['proc-order'], direction, 3, ['Triggering']));
  impacts.push(impact(['app-kafka-connect'], direction, 5, ['Specialization', 'Flow']));
}

// ---------------------------------------------------------------- expansion counts (HLP-5)

function expansion(id, visible) {
  const vis = new Set(visible.map(eid));
  const counts = {};
  for (const direction of DIRECTIONS) counts[direction] = hiddenNeighbours(store, eid(id), vis, { direction }).size;
  return {
    element: id, visible, counts,
    hidden: sorted([...hiddenNeighbours(store, eid(id), vis)].map(exmi)),
    byType: hiddenByType(store, eid(id), vis),
  };
}

const expansions = [];
for (const e of elements) {
  expansions.push(expansion(e.xmiIdentifier, [e.xmiIdentifier]));
}
expansions.push(expansion('app-erp', ['app-erp', 'app-erp-billing', 'app-kafka', 'sw-db']));
expansions.push(expansion('proc-order', ['proc-order', 'junc-and', 'proc-invoice']));
expansions.push(expansion('proc-order', ['proc-order', 'proc-invoice', 'proc-ship']));
expansions.push(expansion('app-kafka', ['app-kafka', 'app-shop', 'app-erp', 'grp-core', 'app-kafka-connect', 'req-trace']));
expansions.push(expansion('app-shop', all));

// ---------------------------------------------------------------- nesting (HLP-2)

function nesting(set, assignment) {
  const els = set.map(x => store.element(eid(x)));
  const rels = store.relationshipsForDiagram(new Set(els.map(e => e.id)));
  const n = computeNesting(els, rels, { assignment });
  const parentOf = {};
  for (const [child, parent] of n.parentOf) parentOf[exmi(child)] = exmi(parent);
  return {
    elements: set, assignment, parentOf,
    nestedRelationships: sorted([...n.nestedRelIds].map(rxmi)),
    ancestorRelationships: sorted([...n.ancestorEdgeIds].map(rxmi)),
  };
}

const nestings = [
  nesting(all, false),
  nesting(all, true),
  nesting(['app-erp', 'app-erp-billing', 'app-erp-stock', 'grp-core', 'app-kafka'], false),
  nesting(['fac-dc', 'node-srv', 'sw-db', 'app-erp'], true),
  nesting(['role-clerk', 'proc-order'], false),
  nesting(['role-clerk', 'proc-order'], true),
];

// Folders (HLP-7) and the property index (HLP-9) are not exported: the browser
// asks the API for them since it became a v2 client, so it has no rule of its
// own to compare with any more. build_parity.py keeps what the browser computed
// for them before.

// ---------------------------------------------------------------- layers (appendix A)

const layers = {};
for (const t of ELEMENT_TYPES) layers[t] = layerOf(t).key;

writeFileSync(outFile, JSON.stringify({
  model: { elements: elements.length, relationships: store.relationships.size },
  defaultImpactTypes: DEFAULT_TYPES,
  layers, neighbourhoods, relationshipsOfSets, impacts, expansions, nestings,
}, null, 1) + '\n');
console.log(`${neighbourhoods.length} neighbourhoods, ${relationshipsOfSets.length} sets, ${impacts.length} impacts, ` +
  `${expansions.length} expansions, ${nestings.length} nestings`);
