import { Upload, BookOpen, Table2, MessageSquareQuote } from 'lucide-react';
const steps = [
  { icon: Upload, title: 'Upload your paper', text: 'Add a research PDF to your private library. Your papers stay connected to your account.' },
  { icon: BookOpen, title: 'Find your way through it', text: 'Explore a structured reader and section outline, with page references that help you return to the original paper.' },
  { icon: Table2, title: 'Look closer at the results', text: 'Inspect extracted tables and figures, read their captions, and export material for your own research notes.' },
  { icon: MessageSquareQuote, title: 'Ask, read, and verify', text: 'Ask about methods, findings, and limitations. Read answers alongside the supporting passages and follow citations back to their sources.' },
];
export function FeatureSections() {
  return <section className="border-t border-academic-border py-16 sm:py-20"><div className="mx-auto max-w-6xl px-4 sm:px-6">
    <div className="max-w-2xl mb-10"><p className="text-sm font-semibold text-academic-olive mb-3">From paper to understanding</p><h2 className="text-2xl sm:text-3xl font-bold tracking-tight">More time thinking. Less time searching.</h2><p className="mt-4 text-academic-secondary leading-relaxed">A focused workspace for reading research, exploring results, and checking answers against the paper itself.</p></div>
    <div className="grid gap-5 sm:grid-cols-2">{steps.map(({ icon: Icon, title, text }, index) => <article key={title} className="product-card p-6 sm:p-8">
      <div className="flex items-center justify-between mb-5"><span className="p-3 rounded-xl bg-academic-muted text-academic-olive"><Icon size={22}/></span><span className="text-sm text-academic-secondary">0{index + 1}</span></div>
      <h3 className="font-semibold text-lg mb-3">{title}</h3><p className="text-sm leading-relaxed text-academic-secondary">{text}</p>
    </article>)}</div>
    <p className="text-xs text-academic-secondary mt-6">Answers depend on the content available in each paper. Check the cited sources before relying on a conclusion.</p>
  </div></section>;
}
