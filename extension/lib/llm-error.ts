export class LlmError extends Error {
  constructor(message: string, public status?: number) {
    super(message);
  }
}
