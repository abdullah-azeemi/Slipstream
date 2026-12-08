import type { Metadata } from 'next'

// The demo page is a client component, so its link preview lives here.
const IMAGE = { url: '/blog/analyst/analyst-share.jpg', width: 1200, height: 630 }

export const metadata: Metadata = {
  title: 'Pitwall analyst demo | Slipstream',
  description:
    'Watch the Pitwall agent answer an F1 question: it plans the steps, runs Python on 2026 Singapore GP lap data and shows every step as a graph.',
  alternates: { canonical: '/analyst/demo' },
  openGraph: {
    title: 'Watch an F1 agent work through a race question',
    description: 'Every step the Pitwall agent takes, drawn as a live graph, with the answer and its evidence.',
    type: 'website',
    images: [IMAGE],
  },
  twitter: { card: 'summary_large_image' },
}

export default function AnalystDemoLayout({ children }: { children: React.ReactNode }) {
  return children
}
