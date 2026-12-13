// Execute only the locally pinned official applyTemplate.ts. This is a focused
// algorithm oracle, not a renderer or a replacement for SDK integration tests.
import { readFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
import vm from 'node:vm';
const sourceUrl = new URL('../../design/sources/divkit/client/web/divkit/src/utils/applyTemplate.ts', import.meta.url);
let source = readFileSync(sourceUrl, 'utf8');
source = source.replace(/^import .*;\r?\n/gm, '');
source = stripTypeScriptTypes(source).replace(/^export /gm, '');
const applyTemplate = vm.runInNewContext(source + '\napplyTemplate;', { wrapError: error => error });
const fixtures = JSON.parse(readFileSync(0, 'utf8'));
function expand(node, context, templates, depth = 0) {
    if (depth > 32) throw Error('Reference fixture exceeded depth limit');
    for (let i = 0; node.type in templates; i++) {
        if (i > 32) throw Error('Reference fixture exceeded inheritance limit');
        ({ json: node, templateContext: context } = applyTemplate(node, context, templates, error => { throw error; }));
    }
    // Fixture traversal is intentionally limited to static container.items.
    if (node.type === 'container' && Array.isArray(node.items)) {
        node = { ...node, items: node.items.map(child => expand(child, context, templates, depth + 1)) };
    }
    return node;
}
const results = fixtures.map(fixture => {
    const context = { values: fixture.context_values || {} };
    if (fixture.nested) return { json: expand(fixture.usage, context, fixture.templates) };
    const result = applyTemplate(fixture.usage, context, fixture.templates, error => { throw error; });
    return { json: result.json, values: result.templateContext.values };
});
process.stdout.write(JSON.stringify(results));
