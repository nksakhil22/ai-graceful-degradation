import { ServiceCard } from './ServiceCard';
import type { ServiceMetrics } from './ServiceCard';

interface ServiceHealthGridProps {
  services: ServiceMetrics[];
  onKill?: (serviceName: string) => void;
}

export function ServiceHealthGrid({ services, onKill }: ServiceHealthGridProps) {
  return (
    <div className="grid grid-cols-3 gap-4">
      {services.map((service) => (
        <ServiceCard key={service.name} service={service} onKill={onKill} />
      ))}
    </div>
  );
}
