type Recognition = {
  lang: string;
  onresult: (event: { results: { 0: { transcript: string } }[] }) => void;
  onend: () => void;
  onerror: () => void;
  start: () => void;
  stop: () => void;
};

const Recognizer = (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition;

export const canListen = Boolean(Recognizer);

export function listen(onText: (text: string) => void, onEnd: () => void): () => void {
  const recognition: Recognition = new Recognizer();
  recognition.lang = "en-IN";
  recognition.onresult = (event) => onText(event.results[0][0].transcript);
  recognition.onend = onEnd;
  recognition.onerror = onEnd;
  recognition.start();
  return () => recognition.stop();
}

export function speak(text: string): void {
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text.replace(/[*_#`]/g, ""));
  utterance.lang = "en-IN";
  speechSynthesis.speak(utterance);
}
