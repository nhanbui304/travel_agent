import { useRef, useState } from "react";
import type { Answer } from "./api";
import { askChat, askChatPicture, readChat, type ChatMessage, type Conversation } from "./chat";
import { readKeys } from "./ownKeys";
import { pictureProblem } from "./tourPicture";

export type Pending = { text: string; picture?: boolean };

/** The conversation of one trip. It goes on while the box is minimised. */
export function useChat(tripId: string) {
  const [messages, setMessages] = useState<ChatMessage[] | null>(null);
  const [text, setText] = useState("");
  const [picture, setPicture] = useState<File | null>(null);
  /** What was sent and has no answer yet. */
  const [asking, setAsking] = useState<Pending | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [left, setLeft] = useState<number | undefined>(undefined);

  // Goes up when something newer than a running load is shown, so that load cannot undo it.
  const shown = useRef(0);
  const inFlight = useRef(false);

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

  const choosePicture = (file: File | null) => {
    const wrong = file && pictureProblem(file);
    setProblem(wrong);
    if (!wrong) setPicture(file);
  };

  const ask = async (wanted: string, day?: number) => {
    const question = wanted.trim();
    if (!question) return;
    // One at a time: this one waits in the box.
    if (asking !== null || inFlight.current) return day === undefined && setText(question);
    inFlight.current = true;
    setAsking({ text: question });
    setProblem(null);
    setText("");
    const answer = await askChat(tripId, question, day);
    inFlight.current = false;
    setAsking(null);
    shown.current++;
    if (answer.ok) return show(answer.body);
    if (answer.status === 429) setLeft(0);
    setProblem(answer.message);
    // Nothing was kept on the server, so the question goes back into the box. A suggestion has its own button:
    // sent as plain words, it would replan the day instead of adding to it.
    if (day === undefined) setText((typed) => typed || question);
  };

  const askPicture = async (file: File, wanted: string) => {
    if (asking !== null || inFlight.current) return;
    const question = wanted.trim();
    inFlight.current = true;
    setAsking({ text: question, picture: true });
    setProblem(null);
    setText("");
    setPicture(null);
    const answer = await askChatPicture(tripId, file, question);
    inFlight.current = false;
    setAsking(null);
    shown.current++;
    if (answer.ok) return show(answer.body);
    if (answer.status === 429) setLeft(0);
    setProblem(answer.message);
    if (question) setText((typed) => typed || question);
    setPicture((chosen) => chosen ?? file);
  };

  /** Shows an updated message (after applying/dismissing a proposal or looking up a place). */
  const settle = async (work: Promise<Answer<{ message: ChatMessage }>>): Promise<ChatMessage | null> => {
    setProblem(null);
    const answer = await work;
    if (!answer.ok) {
      setProblem(answer.message);
      return null;
    }
    shown.current++;
    const { message } = answer.body;
    setMessages((known) => known && known.map((old) => (old.id === message.id ? message : old)));
    return message;
  };

  return { messages, left, text, setText, picture, choosePicture, asking, problem, load, ask, askPicture, settle };
}

export type Chat = ReturnType<typeof useChat>;
