/**
 * Backend base URL.
 * Set EXPO_PUBLIC_API_URL when starting Expo (see .env.example / README):
 *   Android emulator: http://10.0.2.2:8000
 *   Physical device:  http://<your-LAN-IP>:8000
 */
export const API_BASE_URL: string = process.env.EXPO_PUBLIC_API_URL ?? 'http://10.0.2.2:8000';
