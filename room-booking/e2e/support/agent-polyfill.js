// A stand-in for the browser's WebMCP host (navigator.modelContext), injected with page.addInitScript before the app
// loads. It plays the agent: it keeps the tools the page registers, honours the AbortSignal the page passes, refuses a
// second tool with the same name (as the spec draft does), and calls execute() the way an agent would, with a client
// object whose requestUserInteraction() hands control to the page (here: the page's own confirm dialog).
(() => {
  const tools = new Map();
  const kept = new Map();
  const log = { registered: [], removed: [], duplicates: [], interactions: 0 };
  const modelContext = {
    registerTool(tool, options = {}) {
      if (!tool || typeof tool.name !== 'string' || typeof tool.execute !== 'function') throw new TypeError('tool needs a name and execute()');
      if (tools.has(tool.name)) { log.duplicates.push(tool.name); throw new DOMException(`Tool ${tool.name} is already registered`, 'InvalidStateError'); }
      tools.set(tool.name, tool);
      log.registered.push(tool.name);
      options.signal?.addEventListener('abort', () => { tools.delete(tool.name); log.removed.push(tool.name); }, { once: true });
    },
    unregisterTool(name) { tools.delete(name); log.removed.push(name); },
  };
  Object.defineProperty(navigator, 'modelContext', { value: modelContext, configurable: true });
  const describe = (t) => JSON.parse(JSON.stringify({ name: t.name, description: t.description, inputSchema: t.inputSchema, annotations: t.annotations ?? {} }));
  window.__agent = {
    names: () => [...tools.keys()].sort(),
    definition: (name) => (tools.has(name) ? describe(tools.get(name)) : null),
    definitions: () => [...tools.values()].map(describe),
    log: () => JSON.parse(JSON.stringify(log)),
    /** Keep a reference to a tool, as a careless agent might, so a test can call it after the page withdrew it. */
    keep: (name) => { kept.set(name, tools.get(name)); return Boolean(kept.get(name)); },
    callKept: (name, args) => kept.get(name).execute(args, {}),
    /** Call a tool as an agent. withInteraction=false gives a client without requestUserInteraction. */
    async call(name, args, withInteraction = true) {
      const tool = tools.get(name);
      if (!tool) throw new Error(`No tool ${name}; registered: ${[...tools.keys()].join(', ')}`);
      const client = withInteraction ? { requestUserInteraction: async (callback) => { log.interactions += 1; return callback(); } } : {};
      return tool.execute(args, client);
    },
  };
})();
