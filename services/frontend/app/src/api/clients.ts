import axios from 'axios';

declare global {
  interface Window {
    __CONFIG__?: {
      GATEWAY_URL?: string;
      AGENT_URL?: string;
    };
  }
}

const runtimeConfig =
  (typeof window !== 'undefined' && window.__CONFIG__) || {};

const gatewayBaseURL =
  runtimeConfig.GATEWAY_URL ||
  (import.meta.env.VITE_GATEWAY_URL as string | undefined) ||
  'http://localhost:8080';

const agentBaseURL =
  runtimeConfig.AGENT_URL ||
  (import.meta.env.VITE_AGENT_URL as string | undefined) ||
  'http://localhost:8010';

export const gatewayClient = axios.create({
  baseURL: gatewayBaseURL,
  timeout: 5000,
});

export const agentClient = axios.create({
  baseURL: agentBaseURL,
  timeout: 5000,
});
