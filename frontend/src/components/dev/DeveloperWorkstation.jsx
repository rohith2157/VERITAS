import React, { useState } from 'react';
import { Activity, Terminal } from 'lucide-react';
import { Tabs } from '../ui';
import ApiPlayground from './ApiPlayground';
import HealthPanel from './HealthPanel';
import './dev.css';

const TABS = [
  { id: 'api', label: 'API playground', icon: Terminal },
  { id: 'health', label: 'Service health', icon: Activity },
];

/** Content of the developer dialog. App.jsx supplies the title and the close button. */
export default function DeveloperWorkstation() {
  const [tab, setTab] = useState('api');
  return (
    <div className="dv">
      <p className="dv-lead">Send real requests to both services. Your requests stay in this window and disappear when you close it.</p>
      <Tabs tabs={TABS} active={tab} onChange={setTab} label="Developer tools" />
      {/* The playground stays mounted, so its history survives a tab change. */}
      <div hidden={tab !== 'api'}><ApiPlayground /></div>
      {tab === 'health' && <HealthPanel />}
    </div>
  );
}
