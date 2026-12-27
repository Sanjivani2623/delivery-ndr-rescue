export default { build: { outDir: "../backend/static", emptyOutDir: true }, server: { proxy: { "/api": "http://localhost:8000" } }, esbuild: { jsx: "automatic" } };
