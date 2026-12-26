import type { CapacitorConfig } from '@capacitor/cli'

const config: CapacitorConfig = {
  appId: 'ai.sentinel.football',
  appName: 'Sentinel AI',
  // scripts/build_app.py builds outside the repository, because the working copy may be in a synced folder.
  webDir: process.env.SENTINEL_WEB_DIR ?? 'dist',
  backgroundColor: '#080d18',
  loggingBehavior: 'debug',
  server: {
    // The computer at home answers over plain HTTP. From an https page the web view would refuse that as
    // mixed content; http://localhost still counts as a secure context.
    androidScheme: 'http',
  },
  plugins: {
    SystemBars: { insetsHandling: 'native', initialViewportFitValueHint: 'cover', style: 'DARK' },
  },
}

export default config
