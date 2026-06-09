export type LinkStatus = 'active' | 'deactivated';

export interface LinkOut {
  id: number;
  code: string;
  short_url: string;
  destination: string;
  status: LinkStatus;
  click_count: number;
  created_at: string;
}

export interface LinkListOut {
  items: LinkOut[];
  total: number;
  page: number;
  page_size: number;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface ApiError {
  error: string;
  message: string;
}

export class ApiException extends Error {
  status: number;
  code: string;
  retryAfter?: number;
  constructor(status: number, code: string, message: string, retryAfter?: number) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
  }
}
