import { useRef, useState } from 'react';
import { Bot, Database, Loader2, Send, Sparkles, Trash2, User } from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Card from '../components/common/Card';
import { askSmartShelfAssistant } from '../services/aiAssistantService.js';

const SUGGESTED_QUESTIONS = [
  'Which products are expiring soon or expired?',
  'Which items have low stock right now?',
  'How are daily and monthly sales performing?',
  'What product bundles help prevent waste?',
];

const INITIAL_MESSAGES = [
  {
    id: 'msg-welcome',
    role: 'assistant',
    content:
      'Hello! I am the SmartShelf AI Assistant. Ask me about expiring batches, low-stock items, FEFO priorities, sales totals, or safe markdown bundles.',
  },
];

/**
 * Interactive AI Assistant chat page for querying inventory, expiry risk, and store strategy.
 */
export default function AiAssistantPage() {
  const [messages, setMessages] = useState(INITIAL_MESSAGES);
  const [input, setInput] = useState('');
  const [useSemanticRetrieval, setUseSemanticRetrieval] = useState(true);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  const nextIdRef = useRef(1);

  async function sendQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    if (!question || isLoading) return;

    setError('');
    const userMessage = {
      id: `user-${nextIdRef.current++}`,
      role: 'user',
      content: question,
    };
    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setIsLoading(true);

    try {
      const result = await askSmartShelfAssistant(question, {
        useSemanticRetrieval,
      });
      const aiMessage = {
        id: `ai-${nextIdRef.current++}`,
        role: 'assistant',
        content: result.reply,
        retrievedContext: Array.isArray(result.retrieved_context)
          ? result.retrieved_context
          : [],
        semanticUsed: Boolean(result.semantic_retrieval_used),
        safetyNote: result.safety_note || '',
      };
      setMessages((prev) => [...prev, aiMessage]);
    } catch (err) {
      setError(err.message || 'Unable to get a response from SmartShelf AI.');
    } finally {
      setIsLoading(false);
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    sendQuestion(input);
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            SmartShelf AI Assistant
          </h2>
          <p className="text-sm text-slate-500">
            Ask natural-language questions about shelf life, stockouts, sales, and waste prevention.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setUseSemanticRetrieval((prev) => !prev)}
            aria-pressed={useSemanticRetrieval}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
              useSemanticRetrieval
                ? 'border-emerald-300 bg-emerald-50 text-emerald-700'
                : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            <span>
              Semantic Context (FAISS): {useSemanticRetrieval ? 'ON' : 'OFF'}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setMessages(INITIAL_MESSAGES)}
            className="inline-flex items-center gap-1.5 self-start rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100 sm:self-auto"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Clear Chat</span>
          </button>
        </div>
      </div>

      <FormAlert type="error" message={error} />

      <Card className="flex flex-col gap-4">
        <div className="flex flex-wrap gap-2">
          {SUGGESTED_QUESTIONS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => sendQuestion(prompt)}
              disabled={isLoading}
              className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-800 disabled:opacity-50"
            >
              {prompt}
            </button>
          ))}
        </div>

        <div
          className="max-h-[420px] min-h-[280px] space-y-3 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50/70 p-4"
          aria-live="polite"
        >
          {messages.map((msg) => {
            const isUser = msg.role === 'user';
            return (
              <div
                key={msg.id}
                className={`flex items-start gap-2.5 ${
                  isUser ? 'flex-row-reverse' : 'flex-row'
                }`}
              >
                <span
                  className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${
                    isUser
                      ? 'bg-slate-900 text-white'
                      : 'bg-emerald-600 text-white'
                  }`}
                >
                  {isUser ? (
                    <User className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Bot className="h-4 w-4" aria-hidden="true" />
                  )}
                </span>
                <div
                  className={`max-w-[82%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                    isUser
                      ? 'bg-slate-900 text-white'
                      : 'border border-slate-200 bg-white text-slate-800 shadow-2xs'
                  }`}
                >
                  <p>{msg.content}</p>
                  {msg.safetyNote && (
                    <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-800">
                      {msg.safetyNote}
                    </p>
                  )}
                  {msg.retrievedContext?.length > 0 && (
                    <div className="mt-2.5 rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-xs">
                      <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-slate-700">
                        <Database className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                        <span>
                          Retrieved Context Passed to Groq ({msg.retrievedContext.length})
                        </span>
                      </div>
                      <ul className="space-y-1 text-slate-600">
                        {msg.retrievedContext.map((ctx) => (
                          <li
                            key={`${ctx.source_table}-${ctx.source_id}`}
                            className="rounded-md bg-white px-2 py-1 ring-1 ring-slate-200/70"
                          >
                            <span className="font-semibold text-slate-800">
                              [{ctx.source_table}#{ctx.source_id} · {(Number(ctx.score) * 100).toFixed(0)}%]
                            </span>{' '}
                            {ctx.title} — {ctx.summary}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            );
          })}

          {isLoading && (
            <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-emerald-600" />
              <span>SmartShelf AI is analyzing inventory...</span>
            </div>
          )}
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question about expiring stock, low inventory, sales, or bundles..."
            aria-label="Ask SmartShelf AI"
            disabled={isLoading}
            className="flex-1 rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-emerald-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={isLoading || !input.trim()}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            <Send className="h-4 w-4" aria-hidden="true" />
            <span>Send</span>
          </button>
        </form>
      </Card>
    </div>
  );
}
