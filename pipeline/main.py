"""
Main entry point for pipeline CLI and web server
"""
import argparse
import sys
from pathlib import Path
import logging

from .config import Config
from .pipeline import Pipeline
from .web_ui import create_app

def setup_logging():
    """Setup logging configuration"""
    logging.basicConfig(
        level=getattr(logging, Config.LOGGING['level']),
        format=Config.LOGGING['format'],
        handlers=[
            logging.FileHandler(Config.LOGGING['file']),
            logging.StreamHandler(sys.stdout)
        ]
    )

def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(description='REDCap Data Pipeline')
    parser.add_argument('--mode', choices=['cli', 'web'], default='web',
                       help='Run mode: cli or web server')
    parser.add_argument('--input', type=str, help='Input file path (for CLI mode)')
    parser.add_argument('--output', type=str, help='Output file path (optional)')
    parser.add_argument('--host', type=str, default=Config.WEB_UI['host'],
                       help='Web server host')
    parser.add_argument('--port', type=int, default=Config.WEB_UI['port'],
                       help='Web server port')
    parser.add_argument('--debug', action='store_true',
                       help='Enable debug mode')
    
    args = parser.parse_args()
    
    setup_logging()
    logger = logging.getLogger(__name__)
    
    if args.mode == 'cli':
        if not args.input:
            logger.error("--input required for CLI mode")
            sys.exit(1)
        
        input_file = Path(args.input)
        output_file = Path(args.output) if args.output else None
        
        logger.info(f"Running pipeline in CLI mode")
        logger.info(f"Input: {input_file}")
        
        pipeline = Pipeline()
        try:
            result = pipeline.run(input_file, output_file)
            logger.info(f"Pipeline completed: {result['version_id']}")
            print(f"\nPipeline completed successfully!")
            print(f"Version ID: {result['version_id']}")
            print(f"Output file: {result['output_file']}")
            print(f"Status: {result['status']}")
        except Exception as e:
            logger.error(f"Pipeline failed: {e}", exc_info=True)
            sys.exit(1)
    
    elif args.mode == 'web':
        from .web_ui import create_app
        app = create_app()
        logger.info(f"Starting web server on {args.host}:{args.port}")
        app.run(host=args.host, port=args.port, debug=args.debug)

if __name__ == '__main__':
    main()

