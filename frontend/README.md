# shadcn/ui + Lucide Icons Next.js Project

A modern Next.js application showcasing the power of shadcn/ui components and Lucide React icons.

## Features

- ⚡ **Next.js 15** with App Router
- 🎨 **shadcn/ui** components for beautiful UI
- 🎯 **Lucide React** icons for consistent iconography
- 🌙 **Dark mode** support
- 📱 **Responsive design** with Tailwind CSS
- 🔧 **TypeScript** for type safety
- ⚡ **ESLint** for code quality

## Getting Started

### Prerequisites

- Node.js 18+ 
- npm or yarn

### Installation

1. Clone the repository:
```bash
git clone <your-repo-url>
cd SiteScribe
```

2. Install dependencies:
```bash
npm install
```

3. Run the development server:
```bash
npm run dev
```

4. Open [http://localhost:3000](http://localhost:3000) in your browser.

## Project Structure

```
src/
├── app/
│   ├── globals.css          # Global styles with shadcn/ui CSS variables
│   ├── layout.tsx           # Root layout component
│   └── page.tsx             # Home page with component showcase
├── components/
│   └── ui/                  # shadcn/ui components
│       ├── button.tsx
│       ├── card.tsx
│       ├── input.tsx
│       ├── label.tsx
│       └── badge.tsx
└── lib/
    └── utils.ts             # Utility functions
```

## Components Used

### shadcn/ui Components
- **Button** - Various button styles and sizes
- **Card** - Content containers with header, content, and description
- **Input** - Form input fields with icons
- **Label** - Form labels
- **Badge** - Status indicators and tags

### Lucide Icons
- **Heart** - Favorites and likes
- **Star** - Premium features
- **Settings** - Configuration
- **User** - User profile
- **Mail** - Email
- **Lock** - Security
- **Search** - Search functionality
- **Bell** - Notifications
- **Home** - Navigation
- **Calendar** - Scheduling
- **MessageCircle** - Messaging
- **Download/Upload** - File operations
- **Trash2** - Delete actions
- **Edit** - Edit functionality
- **Plus** - Add actions
- **Check/X** - Confirm/cancel actions

## Customization

### Adding More shadcn/ui Components

```bash
npx shadcn@latest add [component-name]
```

### Adding More Lucide Icons

```bash
npm install lucide-react
```

Then import and use:
```tsx
import { IconName } from "lucide-react";

<IconName className="w-4 h-4" />
```

## Available Scripts

- `npm run dev` - Start development server
- `npm run build` - Build for production
- `npm run start` - Start production server
- `npm run lint` - Run ESLint

## Learn More

- [Next.js Documentation](https://nextjs.org/docs)
- [shadcn/ui Documentation](https://ui.shadcn.com/)
- [Lucide Icons](https://lucide.dev/)
- [Tailwind CSS](https://tailwindcss.com/)

## License

MIT