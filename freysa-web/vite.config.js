import { defineConfig } from 'vite';

// host: true binds to 0.0.0.0 so you can open the printed Network URL on a phone
// on the same Wi-Fi. Fixed ports keep the demo URL stable.
export default defineConfig({
  server: { host: true, port: 5173, strictPort: false },
  preview: { host: true, port: 4173 },
});
