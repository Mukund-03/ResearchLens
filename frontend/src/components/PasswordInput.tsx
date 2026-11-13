import React, { useState } from 'react';
import { Lock, Eye, EyeOff } from 'lucide-react';

export interface PasswordInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'> {
  icon?: React.ReactNode;
}

export const PasswordInput = React.forwardRef<HTMLInputElement, PasswordInputProps>(
  ({ className = '', placeholder = '••••••••••••', disabled, ...props }, ref) => {
    const [visible, setVisible] = useState(false);

    return (
      <div className="relative flex items-center w-full">
        <Lock className="w-4 h-4 text-[#73766F] absolute left-3 pointer-events-none select-none" />
        <input
          ref={ref}
          type={visible ? 'text' : 'password'}
          placeholder={placeholder}
          disabled={disabled}
          className={`w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] focus:ring-1 focus:ring-[#626B45] rounded-lg pl-9 pr-10 py-2 text-xs text-[#252821] placeholder-[#73766F]/60 focus:outline-none transition-colors font-mono ${className}`}
          {...props}
        />
        <button
          type="button"
          tabIndex={0}
          disabled={disabled}
          onClick={() => setVisible((prev) => !prev)}
          className="absolute right-2.5 p-1 text-[#73766F] hover:text-[#252821] focus:text-[#252821] focus:outline-none transition-colors rounded cursor-pointer disabled:opacity-40"
          aria-label={visible ? 'Hide password' : 'Show password'}
          title={visible ? 'Hide password' : 'Show password'}
        >
          {visible ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      </div>
    );
  }
);

PasswordInput.displayName = 'PasswordInput';

