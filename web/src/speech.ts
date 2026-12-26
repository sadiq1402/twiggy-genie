type Recognition = {
  lang: string;
  onresult: (event: { results: { 0: { transcript: string } }[] }) => void;
  onend: () => void;
  onerror: (event: { error: string }) => void;
  start: () => void;
  stop: () => void;
};

const Recognizer = (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition;

export const canListen = Boolean(Recognizer);

const PROBLEMS: Record<string, string> = {
  network: "This browser has no speech service. Voice works in Google Chrome, or type instead.",
  "not-allowed": "Microphone access is blocked. Allow it for this site, or type instead.",
  "service-not-allowed": "This browser does not allow speech recognition. Type instead.",
  "audio-capture": "No microphone was found.",
  "no-speech": "I did not hear anything. Try again.",
};

export function listen(
  onText: (text: string) => void,
  onEnd: () => void,
  onProblem: (message: string) => void,
): () => void {
  const recognition: Recognition = new Recognizer();
  recognition.lang = "en-IN";
  recognition.onresult = (event) => onText(event.results[0][0].transcript);
  recognition.onend = onEnd;
  recognition.onerror = ({ error }) => {
    // "aborted" is the user pressing the button again
    if (error !== "aborted") onProblem(PROBLEMS[error] ?? `Voice input failed (${error}). Type instead.`);
    onEnd();
  };
  recognition.start();
  return () => recognition.stop();
}

export function speak(text: string): void {
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text.replace(/[*_#`]/g, ""));
  utterance.lang = "en-IN";
  speechSynthesis.speak(utterance);
}
