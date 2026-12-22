import { useRef, useState } from "react";
import type { Answer } from "./api";
import { askChat, readChat, type ChatMessage, type Conversation } from "./chat";
import { readKeys } from "./ownKeys";

/** The conversation of one trip. It goes on while the box is minimised. */
export function useChat(tripId: string) {
  const [messages, setMessages] = useState<ChatMessage[] | null>(null);
  const [text, setText] = useState("");
  /** What was sent and has no answer yet. */
  const [asking, setAsking] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [left, setLeft] = useState<number | undefined>(undefined);

  // Goes up when something newer than a running load is shown, so that load cannot undo it.
  const shown = useRef(0);

  const show = (conversation: Conversation) => {
    setMessages(conversation.messages);
    setLeft(readKeys().gemini ? undefined : conversation.left);
  };

  const load = async () => {
    const started = shown.current;
    const answer = await readChat(tripId);
    if (started !== shown.current) return;
    if (answer.ok) show(answer.body);
    else setProblem(answer.message);
  };

  const ask = async (wanted: string, day?: number) => {
    const question = wanted.trim();
    if (!question) return;
    // One at a time: this one waits in the box.
    if (asking !== null) return day === undefined && setText(question);
    setAsking(question);
    setProblem(null);
    setText("");
    const answer = await askChat(tripId, question, day);
    setAsking(null);
    shown.current++;
    if (answer.ok) return show(answer.body);
    if (answer.status === 429) setLeft(0);
    setProblem(answer.message);
    // Nothing was kept on the server, so the question goes back into the box. A suggestion has its own button:
    // sent as plain words, it would replan the day instead of adding to it.
    if (day === undefined) setText((typed) => typed || question);
  };

  /** Shows what became of a proposal. */
  const settle = async (work: Promise<Answer<{ message: ChatMessage }>>) => {
    setProblem(null);
    const answer = await work;
    if (!answer.ok) return setProblem(answer.message);
    shown.current++;
    const { message } = answer.body;
    setMessages((known) => known && known.map((old) => (old.id === message.id ? message : old)));
  };

  return { messages, left, text, setText, asking, problem, load, ask, settle };
}

export type Chat = ReturnType<typeof useChat>;
